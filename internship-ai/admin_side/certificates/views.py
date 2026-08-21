from io import BytesIO
import zipfile

from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import Q
from django.core.files.base import ContentFile
from django.contrib.auth.decorators import login_required

from accounts.decorators import admin_required
from accounts.models import User
from institutions.models import Institution
from courses.models import Course
from internships.models import Internship
from applications.models import Application
from .models import Certificate, CertificateTemplate
from .utils import generate_single_certificate


# ─────────────────────────────────────────────
# CERTIFICATE LIST
# ─────────────────────────────────────────────

@admin_required
def certificate_list(request):
    """List all certificates"""
    certificates = Certificate.objects.select_related(
        'application__student',
        'application__course',
        'application__internship',
        'approved_by'
    ).all()
    templates = CertificateTemplate.objects.all()
    return render(request, 'admin/certificates.html', {
        'certificates': certificates,
        'templates': templates
    })


# ─────────────────────────────────────────────
# CERTIFICATE DETAIL
# ─────────────────────────────────────────────

@admin_required
def certificate_detail(request, certificate_id):
    """View certificate details"""
    certificate = get_object_or_404(Certificate, id=certificate_id)
    return render(request, 'admin/certificate_detail.html', {
        'certificate': certificate
    })


# ─────────────────────────────────────────────
# GENERATE CERTIFICATES (main generator page)
# ─────────────────────────────────────────────

@admin_required
def generate_certificates_view(request):
    """Certificate generator page — select institution, program, students, template"""

    institutions = Institution.objects.all()
    templates = CertificateTemplate.objects.all()

    students = []
    courses = []
    internships = []

    selected_college_id = request.GET.get('college_id')
    selected_program_id = request.GET.get('program_id')

    # Load courses + internships for selected institution
    if selected_college_id and selected_college_id.isdigit():
        institution_id = int(selected_college_id)

        courses = Course.objects.filter(
            institution_id=institution_id,
            is_active=True
        )

        internships = Internship.objects.filter(
            institution_id=institution_id,
            is_active=True
        )

    # Load students for selected program
    if selected_program_id:
        applications = Application.objects.filter(
            status='APPROVED'
        ).filter(
            Q(course_id=selected_program_id) | Q(internship_id=selected_program_id)
        ).select_related('student')

        for app in applications:
            student = app.student
            cert = getattr(app, 'certificate', None)

            student.app_status = app.status
            student.cert_status = cert.status if cert else 'NONE'
            student.is_eligible = student.cert_status != 'ISSUED'

            students.append(student)

    # Handle POST — generate certificates
    if request.method == 'POST':
        student_ids = request.POST.getlist('selected_students')
        template_id = request.POST.get('template_id')
        program_id = request.POST.get('program_id')

        if student_ids and template_id and program_id:
            template = get_object_or_404(CertificateTemplate, id=template_id)
            issued_count = 0

            for student_id in student_ids:
                student = get_object_or_404(User, id=student_id)

                application = Application.objects.filter(
                    student=student,
                    status='APPROVED'
                ).filter(
                    Q(course_id=program_id) | Q(internship_id=program_id)
                ).first()

                if application:
                    cert, created = Certificate.objects.get_or_create(
                        application=application,
                        defaults={
                            'status': 'ISSUED',
                            'issued_by': request.user,
                            'issued_date': timezone.now().date(),
                            'is_eligible': True,
                            'template': template
                        }
                    )

                    # Always update in case cert already existed
                    cert.status = 'ISSUED'
                    cert.template = template
                    cert.issued_by = request.user
                    cert.issued_date = timezone.now().date()
                    cert.is_eligible = True

                    if not cert.certificate_number:
                        cert.generate_certificate_number()

                    cert.save()
                    issued_count += 1

            if issued_count > 0:
                messages.success(request, f'{issued_count} certificate(s) generated successfully.')
            else:
                messages.warning(request, 'No valid applications found.')

            return redirect('certificate_list')

    return render(request, 'certificates/generator.html', {
        'colleges': institutions,
        'templates': templates,
        'students': students,
        'courses': courses,
        'internships': internships,
        'selected_college_id': int(selected_college_id) if selected_college_id and selected_college_id.isdigit() else None,
        'selected_program_id': selected_program_id or ''
    })


# ─────────────────────────────────────────────
# APPROVE CERTIFICATE
# ─────────────────────────────────────────────

@admin_required
def approve_certificate(request, certificate_id):
    """Approve a certificate and mark it as ISSUED so student can download"""
    certificate = get_object_or_404(Certificate, id=certificate_id)

    if not certificate.is_eligible:
        messages.error(request, 'Cannot approve certificate. Student does not meet eligibility criteria.')
        return redirect('certificate_detail', certificate_id=certificate_id)

    certificate.status = 'ISSUED'
    certificate.approved_by = request.user
    certificate.issued_by = request.user
    certificate.issued_date = timezone.now().date()

    if not certificate.certificate_number:
        certificate.generate_certificate_number()

    certificate.save()

    messages.success(
        request,
        f'Certificate for {certificate.application.student.username} approved and issued. Student can now download it.'
    )
    return redirect('certificate_list')


# ─────────────────────────────────────────────
# ISSUE CERTIFICATE
# ─────────────────────────────────────────────

@admin_required
def issue_certificate(request, certificate_id):
    """Confirm certificate status and redirect"""
    certificate = get_object_or_404(Certificate, id=certificate_id)

    if certificate.status != 'ISSUED':
        certificate.status = 'ISSUED'
        certificate.approved_by = request.user
        certificate.issued_by = request.user
        certificate.issued_date = timezone.now().date()

        if not certificate.certificate_number:
            certificate.generate_certificate_number()

        certificate.save()
        messages.success(request, f'Certificate for {certificate.application.student.username} issued successfully.')
    else:
        messages.info(request, 'This certificate is already issued and available for student download.')

    return redirect('certificate_list')


# ─────────────────────────────────────────────
# REVOKE CERTIFICATE
# ─────────────────────────────────────────────

@admin_required
def revoke_certificate(request, certificate_id):
    """Revoke a certificate"""
    certificate = get_object_or_404(Certificate, id=certificate_id)

    if request.method == 'POST':
        certificate.status = 'REVOKED'
        certificate.remarks = request.POST.get('remarks', 'Revoked by admin')
        certificate.save()
        messages.success(request, 'Certificate revoked.')
        return redirect('certificate_list')

    return render(request, 'admin/revoke_certificate.html', {
        'certificate': certificate
    })


# ─────────────────────────────────────────────
# ELIGIBLE STUDENTS
# ─────────────────────────────────────────────

@admin_required
def eligible_students(request):
    """List students eligible for certificates"""
    approved_applications = Application.objects.filter(
        status='APPROVED'
    ).select_related('student', 'course', 'internship')

    eligible_list = []
    for app in approved_applications:
        cert = getattr(app, 'certificate', None)
        if cert is None or cert.status in ['PENDING', 'APPROVED']:
            eligible_list.append({
                'application': app,
                'certificate': cert
            })

    return render(request, 'admin/eligible_students.html', {
        'eligible_list': eligible_list
    })


# ─────────────────────────────────────────────
# REGENERATE / DELETE / ADD TEMPLATE
# ─────────────────────────────────────────────

@admin_required
def regenerate_certificate(request, certificate_id):
    """Reset certificate status so it can be re-issued"""
    certificate = get_object_or_404(Certificate, id=certificate_id)
    certificate.status = 'APPROVED'
    certificate.save()
    messages.info(request, f'Certificate for {certificate.application.student.username} reset to APPROVED.')
    return redirect('certificate_list')


@admin_required
def delete_certificate(request, certificate_id):
    """Delete a certificate record"""
    certificate = get_object_or_404(Certificate, id=certificate_id)
    student_name = certificate.application.student.username
    certificate.delete()
    messages.success(request, f'Certificate for {student_name} deleted successfully.')
    return redirect('certificate_list')


@admin_required
def add_certificate_template(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        x = request.POST.get('name_x_axis')
        y = request.POST.get('name_y_axis')
        font = request.POST.get('font_size')
        image = request.FILES.get('background_image')

        if not image:
            messages.error(request, 'Please upload a background image.')
            return redirect('add_template')

        CertificateTemplate.objects.create(
            name=name,
            name_x_axis=x,
            name_y_axis=y,
            font_size=font,
            background_image=image
        )

        messages.success(request, 'Template created successfully.')
        return redirect('generate_certs')

    return render(request, 'certificates/add_template.html')