import logging

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse

logger = logging.getLogger(__name__)


def send_case_notification(complaint, recipient, subject, message, request=None):
    """Send a minimal case notice without including the complaint's sensitive text."""
    if not recipient or not recipient.email:
        return
    body = f"{message}\n\nReference: {complaint.reference}\nCurrent status: {complaint.get_status_display()}"
    if request is not None:
        body += f"\n\nOpen Campus Resolve: {request.build_absolute_uri(reverse('complaint_detail', args=[complaint.pk]))}"
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient.email], fail_silently=False)
    except Exception:
        # Email outages must not prevent a complaint or progress update from being saved.
        logger.exception('CampusResolve notification failed for complaint %s', complaint.reference)
