import pytest
from django.contrib.admin.sites import AdminSite
from django.forms.models import model_to_dict
from django.test import RequestFactory
from django.utils import timezone

from ..admin import TenantMembershipAdmin
from ..constants import TenantUserRole
from ..models import TenantMembership

pytestmark = pytest.mark.django_db


class TestTenantMembershipAdmin:
    def test_get_queryset_shows_pending_memberships(self, tenant_membership_factory, admin_user):
        """Test that admin shows both accepted and pending memberships"""
        # Create accepted and pending memberships
        accepted = tenant_membership_factory(is_accepted=True)
        pending = tenant_membership_factory(is_accepted=False, invitee_email_address="pending@example.com")

        # Setup admin
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)
        request = RequestFactory().get('/admin/multitenancy/tenantmembership/')
        request.user = admin_user

        # Get queryset
        queryset = admin.get_queryset(request)

        # Both should be visible
        assert accepted in queryset
        assert pending in queryset
        assert queryset.count() >= 2

    def test_user_display_with_user(self, tenant_membership_factory):
        """Test user_display shows email when user exists"""
        membership = tenant_membership_factory(is_accepted=True)
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.user_display(membership)

        assert result == membership.user.email

    def test_user_display_without_user(self, tenant_membership_factory):
        """Test user_display shows dash when user is None"""
        membership = tenant_membership_factory(user=None, is_accepted=False, invitee_email_address="test@example.com")
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.user_display(membership)

        assert result == "—"

    def test_invitee_email_display_pending(self, tenant_membership_factory):
        """Test invitee_email_display shows email for pending invitations"""
        membership = tenant_membership_factory(user=None, is_accepted=False, invitee_email_address="invite@example.com")
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.invitee_email_display(membership)

        assert result == "invite@example.com"

    def test_invitee_email_display_accepted_without_email(self, tenant_membership_factory):
        """Test invitee_email_display shows dash for accepted memberships without invitee email"""
        membership = tenant_membership_factory(is_accepted=True, invitee_email_address="")
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.invitee_email_display(membership)

        assert result == "—"

    def test_invitee_email_display_accepted_with_email(self, tenant_membership_factory):
        """Test invitee_email_display shows historical email for accepted memberships"""
        membership = tenant_membership_factory(is_accepted=True, invitee_email_address="historical@example.com")
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.invitee_email_display(membership)

        assert "historical@example.com" in result
        assert "(accepted)" in result

    def test_status_display_accepted(self, tenant_membership_factory):
        """Test status_display for accepted membership"""
        membership = tenant_membership_factory(is_accepted=True)
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.status_display(membership)

        assert "Accepted" in result
        assert "green" in result

    def test_status_display_pending(self, tenant_membership_factory):
        """Test status_display for pending membership"""
        membership = tenant_membership_factory(is_accepted=False)
        site = AdminSite()
        admin = TenantMembershipAdmin(TenantMembership, site)

        result = admin.status_display(membership)

        assert "Pending" in result
        assert "orange" in result

    def test_change_form_saves_invitation_without_user(self, tenant_membership_factory, admin_user):
        """An admin can change a pending invitation's role without linking a user"""
        membership = tenant_membership_factory(
            user=None, is_accepted=False, invitee_email_address="invite@example.com", role=TenantUserRole.MEMBER
        )
        admin = TenantMembershipAdmin(TenantMembership, AdminSite())
        request = RequestFactory().post('/admin/multitenancy/tenantmembership/')
        request.user = admin_user

        form_class = admin.get_form(request, membership, change=True)
        data = {k: v for k, v in model_to_dict(membership, fields=form_class.base_fields).items() if v is not None}
        data["role"] = TenantUserRole.ADMIN
        form = form_class(data=data, instance=membership)

        assert form.is_valid(), form.errors
        form.save()
        membership.refresh_from_db()
        assert membership.role == TenantUserRole.ADMIN
        assert membership.user is None

    def test_change_form_saves_accepted_membership_without_invitee_email(self, tenant_membership_factory, admin_user):
        """An admin can change the role of a member added without an invitation, and cannot unlink its user"""
        membership = tenant_membership_factory(is_accepted=True, invitee_email_address="", role=TenantUserRole.MEMBER)
        user, tenant = membership.user, membership.tenant
        admin = TenantMembershipAdmin(TenantMembership, AdminSite())
        request = RequestFactory().post('/admin/multitenancy/tenantmembership/')
        request.user = admin_user

        form_class = admin.get_form(request, membership, change=True)
        assert not {"user", "invitee_email_address", "tenant", "is_accepted"} & set(form_class.base_fields)

        data = {k: v for k, v in model_to_dict(membership, fields=form_class.base_fields).items() if v is not None}
        data["role"] = TenantUserRole.ADMIN
        form = form_class(data=data, instance=membership)

        assert form.is_valid(), form.errors
        form.save()
        membership.refresh_from_db()
        assert membership.role == TenantUserRole.ADMIN
        assert membership.user == user
        assert membership.tenant == tenant
        assert membership.is_accepted is True

    def test_add_form_creates_accepted_membership_with_timestamp(self, user, tenant_factory, admin_user):
        """An admin can add a member directly, and the acceptance date is set"""
        tenant = tenant_factory()
        admin = TenantMembershipAdmin(TenantMembership, AdminSite())
        request = RequestFactory().post('/admin/multitenancy/tenantmembership/add/')
        request.user = admin_user

        form_class = admin.get_form(request, None, change=False)
        data = {
            "user": user.pk,
            "creator": admin_user.pk,
            "tenant": tenant.pk,
            "role": TenantUserRole.MEMBER,
            "is_accepted": True,
            "invitee_email_address": user.email,
        }
        form = form_class(data=data)
        assert form.is_valid(), form.errors
        admin.save_model(request, form.save(commit=False), form, change=False)

        membership = TenantMembership.objects.get(user=user, tenant=tenant)
        assert membership.is_accepted is True
        assert membership.invitation_accepted_at is not None

    def test_change_form_keeps_acceptance_made_meanwhile(self, tenant_membership_factory, admin_user):
        """Saving a role change does not revert an invitation accepted after the form was opened"""
        membership = tenant_membership_factory(is_accepted=False, role=TenantUserRole.MEMBER)
        admin = TenantMembershipAdmin(TenantMembership, AdminSite())
        request = RequestFactory().post('/admin/multitenancy/tenantmembership/')
        request.user = admin_user

        form_class = admin.get_form(request, membership, change=True)
        data = {k: v for k, v in model_to_dict(membership, fields=form_class.base_fields).items() if v is not None}
        data["role"] = TenantUserRole.ADMIN
        form = form_class(data=data, instance=membership)
        assert form.is_valid(), form.errors

        TenantMembership.objects.get_all().filter(pk=membership.pk).update(
            is_accepted=True, invitation_accepted_at=timezone.now()
        )
        admin.save_model(request, form.save(commit=False), form, change=True)

        membership.refresh_from_db()
        assert membership.role == TenantUserRole.ADMIN
        assert membership.is_accepted is True
        assert membership.invitation_accepted_at is not None
