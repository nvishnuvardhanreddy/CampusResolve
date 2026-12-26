from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from complaints.models import Complaint, ComplaintUpdate


class Command(BaseCommand):
    help = 'Create local demo accounts for every role and sample complaints in several stages.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo data can only be seeded when DEBUG=1. This protects production accounts and complaint data.')

        User = get_user_model()
        account_data = {
            'student1': ('student1@demo.campusresolve.local', 'student1', 'Student', User.Role.STUDENT, 'CSD'),
            'student2': ('student2@demo.campusresolve.local', 'student2', 'Student', User.Role.STUDENT, 'CSD'),
            'faculty1': ('faculty1@demo.campusresolve.local', 'faculty1', 'Faculty', User.Role.FACULTY, 'CSD'),
            'faculty2': ('faculty2@demo.campusresolve.local', 'faculty2', 'Faculty', User.Role.FACULTY, 'CSD'),
            'hod': ('hod.csd@demo.campusresolve.local', 'hod_csd', 'CSD HOD', User.Role.HOD, 'CSD'),
            'maintenance': ('maintenance@demo.campusresolve.local', 'maintenance', 'Maintenance Desk', User.Role.MAINTENANCE, 'CSD'),
            'library': ('library@demo.campusresolve.local', 'library', 'Library Desk', User.Role.LIBRARY, 'CSD'),
            'admin': ('admin@demo.campusresolve.local', 'admin_demo', 'System Admin', User.Role.ADMIN, 'CSD'),
        }
        users = {}
        for key, (email, username, name, role, branch) in account_data.items():
            user, _ = User.objects.get_or_create(
                email=email,
                defaults={'username': username, 'first_name': name},
            )
            user.username = username
            user.first_name = name
            user.role = role
            user.branch = branch
            user.email_verified = True
            user.faculty_approved = role == User.Role.FACULTY
            user.is_active = True
            user.is_staff = role == User.Role.ADMIN
            user.is_superuser = role == User.Role.ADMIN
            user.set_unusable_password()
            user.save()
            users[key] = user

        samples = [
            {
                'reference': 'CSD-EDU-101', 'student': 'student1', 'category': 'academics',
                'unit': Complaint.AssignmentUnit.DEPARTMENT, 'assignee': 'faculty1',
                'title': 'Request for additional lab practice hours',
                'description': 'Students would benefit from additional supervised practice time in the department lab.',
                'status': Complaint.Status.PROGRESS,
                'stages': [Complaint.Status.SUBMITTED, Complaint.Status.REVIEW, Complaint.Status.PROGRESS],
            },
            {
                'reference': 'CSD-LIB-102', 'student': 'student2', 'category': 'library',
                'unit': Complaint.AssignmentUnit.LIBRARY, 'assignee': 'library',
                'title': 'Library reference book availability',
                'description': 'Please review the availability of the listed course reference books.',
                'status': Complaint.Status.REVIEW,
                'stages': [Complaint.Status.SUBMITTED, Complaint.Status.REVIEW],
            },
            {
                'reference': 'CSD-MNT-103', 'student': 'student1', 'category': 'facilities',
                'unit': Complaint.AssignmentUnit.FACILITIES, 'assignee': 'maintenance',
                'title': 'Classroom projector needs attention',
                'description': 'The projector in a teaching room needs a maintenance check.',
                'status': Complaint.Status.SUBMITTED,
                'stages': [Complaint.Status.SUBMITTED],
            },
            {
                'reference': 'CSD-IT-104', 'student': 'student2', 'category': 'it_support',
                'unit': Complaint.AssignmentUnit.IT_SUPPORT, 'assignee': 'maintenance',
                'title': 'Campus network access in study area',
                'description': 'Please check the campus network access in the student study area.',
                'status': Complaint.Status.RESOLVED,
                'stages': [Complaint.Status.SUBMITTED, Complaint.Status.REVIEW, Complaint.Status.PROGRESS, Complaint.Status.RESOLVED],
                'resolution': 'Network access was checked and restored.',
            },
            {
                'reference': 'CSD-RAG-105', 'student': 'student1', 'category': 'ragging',
                'unit': Complaint.AssignmentUnit.ANTI_RAGGING, 'assignee': 'hod',
                'title': 'Confidential student safety concern',
                'description': 'A confidential safety concern was submitted for review by the designated campus authority.',
                'status': Complaint.Status.REVIEW,
                'stages': [Complaint.Status.SUBMITTED, Complaint.Status.REVIEW],
            },
            {
                'reference': 'CSD-EXM-106', 'student': 'student2', 'category': 'examinations',
                'unit': Complaint.AssignmentUnit.EXAMINATIONS, 'assignee': 'faculty2',
                'title': 'Clarification on examination notice',
                'description': 'Please clarify the timing shown in a recent examination notice.',
                'status': Complaint.Status.CLOSED,
                'stages': [Complaint.Status.SUBMITTED, Complaint.Status.REVIEW, Complaint.Status.RESOLVED, Complaint.Status.CLOSED],
                'resolution': 'The notice was clarified and the case was closed.',
            },
        ]

        for sample in samples:
            complaint, _ = Complaint.objects.update_or_create(
                reference=sample['reference'],
                defaults={
                    'student': users[sample['student']],
                    'assigned_to': users[sample['assignee']],
                    'category': sample['category'],
                    'assigned_unit': sample['unit'],
                    'title': sample['title'],
                    'description': sample['description'],
                    'status': sample['status'],
                    'resolution': sample.get('resolution', ''),
                },
            )
            for index, stage in enumerate(sample['stages']):
                entry_type = ComplaintUpdate.EntryType.SYSTEM if index == 0 else ComplaintUpdate.EntryType.STATUS
                message = (
                    'Demo complaint submitted and added to the review queue.' if index == 0
                    else f'Demo status updated to {dict(Complaint.Status.choices)[stage]}.'
                )
                ComplaintUpdate.objects.get_or_create(
                    complaint=complaint,
                    entry_type=entry_type,
                    status_snapshot=stage,
                    message=message,
                    defaults={
                        'author': users[sample['student']] if index == 0 else users[sample['assignee']],
                        'visible_to_student': True,
                    },
                )

        self.stdout.write(self.style.SUCCESS(
            'Seeded 8 local demo accounts and 6 sample complaints across submitted, review, progress, resolved, and closed stages.'
        ))
