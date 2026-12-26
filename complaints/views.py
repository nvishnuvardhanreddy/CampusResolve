from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET
from accounts.models import User
from .forms import ComplaintAssignmentForm, ComplaintFilterForm, ComplaintForm, UpdateForm
from .models import Complaint, ComplaintUpdate
from .notifications import send_case_notification

ACTIVE_STATUSES = (Complaint.Status.SUBMITTED, Complaint.Status.REVIEW, Complaint.Status.PROGRESS)
COMPLETED_STATUSES = (Complaint.Status.RESOLVED, Complaint.Status.CLOSED)

DEFAULT_ASSIGNMENT_UNIT = {
    'academics': Complaint.AssignmentUnit.DEPARTMENT,
    'library': Complaint.AssignmentUnit.LIBRARY,
    'facilities': Complaint.AssignmentUnit.FACILITIES,
    'administration': Complaint.AssignmentUnit.ADMINISTRATION,
    'hostel': Complaint.AssignmentUnit.HOSTEL,
    'transport': Complaint.AssignmentUnit.TRANSPORT,
    'it_support': Complaint.AssignmentUnit.IT_SUPPORT,
    'examinations': Complaint.AssignmentUnit.EXAMINATIONS,
    'accounts': Complaint.AssignmentUnit.ACCOUNTS,
    'harassment': Complaint.AssignmentUnit.STUDENT_SUPPORT,
    'ragging': Complaint.AssignmentUnit.ANTI_RAGGING,
    'other': Complaint.AssignmentUnit.OTHER,
}

def home(request): return render(request, 'home.html')

def dashboard_scope(user):
    if user.is_superuser or user.role == 'admin' or user.role == 'faculty':
        if user.role == 'faculty' and not user.is_superuser:
            return Complaint.objects.filter(assigned_to=user), 'workload'
        return Complaint.objects.all(), 'college'
    if user.role == 'hod':
        return Complaint.objects.filter(student__branch=user.branch), 'department'
    if user.role == 'student':
        return Complaint.objects.filter(student=user), 'personal'
    if user.role in ('maintenance', 'library'):
        return Complaint.objects.filter(assigned_to=user), 'assigned'
    return Complaint.objects.none(), 'personal'

def get_counts(user):
    qs, scope = dashboard_scope(user)
    row = qs.aggregate(
        total=Count('id'),
        active=Count('id', filter=Q(status__in=ACTIVE_STATUSES)),
        submitted=Count('id', filter=Q(status=Complaint.Status.SUBMITTED)),
        review=Count('id', filter=Q(status=Complaint.Status.REVIEW)),
        progress=Count('id', filter=Q(status=Complaint.Status.PROGRESS)),
        completed=Count('id', filter=Q(status__in=COMPLETED_STATUSES)),
    )
    row['scope'] = scope
    return row

@login_required
def dashboard(request):
    if request.user.role == 'faculty' and not request.user.faculty_approved:
        return render(request, 'complaints/faculty_pending.html')
    administrator = request.user.is_superuser or request.user.role == 'admin'
    role = request.user.role
    department_summaries = None
    if administrator:
        base_qs = Complaint.objects.all()
        complaints_heading = 'All college complaints'
    elif role == 'student':
        department_summaries = Complaint.objects.filter(
            student__branch=request.user.branch,
        ).exclude(student=request.user).order_by('-created_at')
        base_qs = Complaint.objects.filter(student=request.user)
        complaints_heading = 'My complaints'
    elif role == 'hod':
        base_qs = Complaint.objects.filter(student__branch=request.user.branch)
        complaints_heading = f'{request.user.get_branch_display()} department complaints'
    elif role == 'faculty':
        base_qs = Complaint.objects.filter(Q(assigned_to=request.user) | Q(student=request.user))
        complaints_heading = 'Assigned cases and my submissions'
    elif role in ('maintenance', 'library'):
        base_qs = Complaint.objects.filter(assigned_to=request.user)
        complaints_heading = 'Cases assigned to my service unit'
    else:
        return HttpResponseForbidden('This account role does not have a dashboard.')

    filters = ComplaintFilterForm(request.GET or None, include_department=administrator)
    qs = base_qs
    if filters.is_valid():
        if filters.cleaned_data.get('q'):
            term = filters.cleaned_data['q']
            qs = qs.filter(Q(reference__icontains=term) | Q(title__icontains=term))
        if filters.cleaned_data.get('status'):
            qs = qs.filter(status=filters.cleaned_data['status'])
        if filters.cleaned_data.get('category'):
            qs = qs.filter(category=filters.cleaned_data['category'])
        if administrator and filters.cleaned_data.get('department'):
            qs = qs.filter(student__branch=filters.cleaned_data['department'])
    qs = qs.select_related('student', 'assigned_to').order_by('-updated_at')

    analytics = None
    if administrator or role == 'hod':
        category_labels = dict(Complaint.CATEGORIES)
        category_rows = list(base_qs.values('category').annotate(total=Count('id')).order_by('-total'))
        max_category = max([row['total'] for row in category_rows] or [1])
        for row in category_rows:
            row['label'] = category_labels.get(row['category'], row['category'])
            row['percent'] = max(6, round(row['total'] * 100 / max_category))
        department_rows = []
        if administrator:
            branch_labels = dict(User.Branch.choices)
            department_rows = list(base_qs.values('student__branch').annotate(total=Count('id')).order_by('-total'))
            max_department = max([row['total'] for row in department_rows] or [1])
            for row in department_rows:
                code = row['student__branch']
                row['label'] = branch_labels.get(code, code or 'Not set')
                row['percent'] = max(6, round(row['total'] * 100 / max_department))
        monthly = list(base_qs.annotate(month=TruncMonth('created_at')).values('month').annotate(total=Count('id')).order_by('-month')[:6])
        monthly.reverse()
        max_month = max([row['total'] for row in monthly] or [1])
        for row in monthly:
            row['label'] = row['month'].strftime('%b %Y') if row['month'] else ''
            row['percent'] = max(6, round(row['total'] * 100 / max_month))
        analytics = {'categories': category_rows, 'departments': department_rows, 'monthly': monthly}

    student_department_count = department_summaries.count() if department_summaries is not None else 0
    assigned_total = Complaint.objects.filter(assigned_to=request.user).count() if role == 'faculty' else 0
    return render(request, 'complaints/dashboard.html', {
        'complaints': qs, 'counts': get_counts(request.user),
        'department_summaries': department_summaries,
        'department_summary_count': student_department_count,
        'assigned_total': assigned_total,
        'complaints_heading': complaints_heading,
        'analytics': analytics,
        'filters': filters,
        'administrator': administrator,
        'can_submit': role == 'student' or (role == 'faculty' and request.user.faculty_approved),
    })

@login_required
@require_GET
def dashboard_counts(request):
    if request.user.role == 'faculty' and not request.user.faculty_approved:
        return JsonResponse({'error': 'Faculty account approval is pending.'}, status=403)
    return JsonResponse(get_counts(request.user))

@login_required
def create_complaint(request):
    if request.user.role not in ('student', 'faculty'):
        return HttpResponseForbidden('Only students and approved faculty can submit complaints.')
    if request.user.role == 'faculty' and not request.user.faculty_approved:
        messages.error(request, 'Your faculty account is awaiting administrator approval.')
        return redirect('dashboard')
    if request.method == 'POST':
        form = ComplaintForm(request.POST)
        if form.is_valid():
            complaint = form.save(commit=False)
            complaint.student = request.user
            complaint.assigned_unit = DEFAULT_ASSIGNMENT_UNIT.get(
                complaint.category, Complaint.AssignmentUnit.OTHER,
            )
            complaint.save()
            ComplaintUpdate.objects.create(
                complaint=complaint,
                author=request.user,
                entry_type=ComplaintUpdate.EntryType.SYSTEM,
                status_snapshot=complaint.status,
                message='Complaint submitted and added to the review queue.',
                visible_to_student=True,
            )
            send_case_notification(
                complaint, request.user, 'CampusResolve received your complaint',
                f'Your complaint was received and routed to {complaint.get_assigned_unit_display()}.', request,
            )
            messages.success(request, f'Complaint submitted. Reference: {complaint.reference}')
            return redirect('complaint_detail', pk=complaint.pk)
    else: form = ComplaintForm()
    return render(request, 'complaints/complaint_form.html', {'form': form})

@login_required
def complaint_detail(request, pk):
    complaint = get_object_or_404(Complaint.objects.select_related('student','assigned_to').prefetch_related('updates__author'), pk=pk)
    faculty = request.user.role == 'faculty' and request.user.faculty_approved
    assigned_staff = request.user.role in ('maintenance', 'library') and complaint.assigned_to_id == request.user.id
    administrator = request.user.is_superuser or request.user.role == 'admin'
    hod = request.user.role == 'hod' and complaint.student.branch == request.user.branch
    summary_access = (
        request.user.role == 'student'
        and bool(request.user.branch)
        and complaint.student_id != request.user.id
        and complaint.student.branch == request.user.branch
    )
    allowed = administrator or hod or summary_access or complaint.student_id == request.user.id or (faculty and complaint.assigned_to_id == request.user.id) or assigned_staff
    if not allowed: return render(request, '403.html', status=403)
    staff_access = administrator or hod or (faculty and complaint.assigned_to_id == request.user.id) or assigned_staff
    form = UpdateForm(initial={'status': complaint.status, 'resolution': complaint.resolution})
    assignment_form = ComplaintAssignmentForm(instance=complaint) if administrator else None
    if request.method == 'POST' and staff_access and administrator and request.POST.get('action') == 'assign':
        assignment_form = ComplaintAssignmentForm(request.POST, instance=complaint)
        if assignment_form.is_valid():
            old_unit, old_assignee = complaint.assigned_unit, complaint.assigned_to_id
            assigned = assignment_form.save()
            target = (assigned.assigned_to.get_full_name() or assigned.assigned_to.email) if assigned.assigned_to else 'the unassigned queue'
            ComplaintUpdate.objects.create(
                complaint=complaint, author=request.user,
                entry_type=ComplaintUpdate.EntryType.ASSIGNMENT,
                status_snapshot=assigned.status,
                message=f'Assignment updated: {assigned.get_assigned_unit_display()} -> {target}.',
                visible_to_student=True,
            )
            if assigned.assigned_to_id and assigned.assigned_to_id != old_assignee:
                send_case_notification(
                    assigned, assigned.assigned_to, 'A CampusResolve complaint was assigned to you',
                    f'You have been assigned a complaint in {assigned.get_assigned_unit_display()}.', request,
                )
            if assigned.assigned_unit != old_unit or assigned.assigned_to_id != old_assignee:
                send_case_notification(
                    assigned, assigned.student, 'Your CampusResolve complaint was assigned',
                    f'Your complaint is now assigned to {assigned.get_assigned_unit_display()}.', request,
                )
            messages.success(request, 'Complaint assignment saved.')
            return redirect('complaint_detail', pk=pk)
    elif request.method == 'POST' and staff_access and request.POST.get('action') == 'update':
        form = UpdateForm(request.POST)
        if form.is_valid():
            previous_status = complaint.status
            complaint.status = form.cleaned_data['status']
            complaint.resolution = form.cleaned_data['resolution']
            complaint.save(update_fields=['status','resolution','updated_at'])
            if previous_status != complaint.status:
                ComplaintUpdate.objects.create(
                    complaint=complaint, author=request.user,
                    entry_type=ComplaintUpdate.EntryType.STATUS,
                    status_snapshot=complaint.status,
                    message=f'Status changed from {dict(Complaint.Status.choices).get(previous_status)} to {complaint.get_status_display()}.',
                    visible_to_student=True,
                )
            ComplaintUpdate.objects.create(
                complaint=complaint, author=request.user,
                entry_type=ComplaintUpdate.EntryType.PROGRESS,
                status_snapshot=complaint.status,
                message=form.cleaned_data['message'],
                visible_to_student=form.cleaned_data['visible_to_student'],
            )
            if previous_status != complaint.status or form.cleaned_data['visible_to_student']:
                send_case_notification(
                    complaint, complaint.student, 'Your CampusResolve complaint was updated',
                    'There is a new status or progress update on your complaint.', request,
                )
            messages.success(request, 'Complaint status and update saved.')
            return redirect('complaint_detail', pk=pk)
    elif not (request.method == 'POST' and staff_access and request.POST.get('action') == 'update'):
        form = UpdateForm(initial={'status': complaint.status, 'resolution': complaint.resolution})
    updates = list(complaint.updates.all())
    if complaint.student_id == request.user.id:
        updates = [update for update in updates if update.visible_to_student]
    elif summary_access:
        updates = [
            update for update in updates
            if update.visible_to_student and update.entry_type in (
                ComplaintUpdate.EntryType.SYSTEM, ComplaintUpdate.EntryType.STATUS,
            )
        ]
    latest_status_events = {}
    for update in updates:
        if update.status_snapshot and update.entry_type in (ComplaintUpdate.EntryType.SYSTEM, ComplaintUpdate.EntryType.STATUS):
            latest_status_events[update.status_snapshot] = update.created_at
    status_order = list(Complaint.Status.choices)
    current_position = next((i for i, (key, _) in enumerate(status_order) if key == complaint.status), 0)
    status_timeline = []
    for i, (key, label) in enumerate(status_order):
        status_timeline.append({
            'key': key, 'label': label, 'complete': i <= current_position,
            'current': i == current_position,
            'at': latest_status_events.get(key, complaint.created_at if key == Complaint.Status.SUBMITTED else None),
        })
    return render(request, 'complaints/complaint_detail.html', {
        'complaint': complaint, 'updates': updates, 'form': form,
        'staff_access': staff_access, 'administrator': administrator,
        'summary_access': summary_access,
        'assignment_form': assignment_form, 'status_timeline': status_timeline,
    })
