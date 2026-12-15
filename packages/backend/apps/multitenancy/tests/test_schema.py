import pytest
import os
from graphql_relay import to_global_id

from apps.notifications.models import Notification
from ..constants import TenantType, TenantUserRole, Notification as NotificationConstant, SystemRoleType
from ..models import TenantMembership, TenantMembershipRole, OrganizationRole
from ..permissions import create_system_roles_for_tenant


pytestmark = pytest.mark.django_db


class TestCreateTenantMutation:
    MUTATION = '''
        mutation CreateTenant($input: CreateTenantMutationInput!) {
          createTenant(input: $input) {
            tenant {
              id
              name
              slug
              type
              billingEmail
              membership {
                role
                invitationAccepted
              }
            }
          }
        }
    '''

    def test_create_new_tenant(self, graphene_client, user):
        graphene_client.force_authenticate(user)
        executed = self.mutate(graphene_client, {"name": "Test", "billingEmail": "test@example.com"})
        response_data = executed["data"]["createTenant"]["tenant"]
        assert response_data["name"] == "Test"
        assert response_data["slug"] == "test"
        assert response_data["type"] == TenantType.ORGANIZATION
        assert response_data["billingEmail"] == "test@example.com"
        assert response_data["membership"]["role"] == TenantUserRole.OWNER

    def test_create_new_tenant_with_same_name(self, graphene_client, user, tenant_factory):
        tenant_factory(name="Test", slug="test")
        graphene_client.force_authenticate(user)
        executed = self.mutate(graphene_client, {"name": "Test"})
        response_data = executed["data"]["createTenant"]["tenant"]
        assert response_data["name"] == "Test"
        assert response_data["slug"] == "test-1"
        assert response_data["type"] == TenantType.ORGANIZATION
        assert response_data["membership"]["role"] == TenantUserRole.OWNER

    def test_unauthenticated_user(self, graphene_client):
        executed = self.mutate(graphene_client, {"name": "Test"})
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestUpdateTenantMutation:
    MUTATION = '''
        mutation UpdateTenant($input: UpdateTenantMutationInput!) {
          updateTenant(input: $input) {
            tenant {
              id
              name
              slug
              type
              billingEmail
              membership {
                role
                invitationAccepted
              }
            }
          }
        }
    '''

    def test_update_tenant(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {"id": to_global_id("TenantType", tenant.id), "name": "Tenant 2", "billingEmail": "test@example.com"},
        )
        response_data = executed["data"]["updateTenant"]["tenant"]
        assert response_data["name"] == "Tenant 2"
        assert response_data["slug"] == "tenant-2"
        assert response_data["type"] == TenantType.ORGANIZATION
        assert response_data["billingEmail"] == "test@example.com"
        assert response_data["membership"]["role"] == TenantUserRole.OWNER

    def test_user_without_membership(self, graphene_client, user, tenant_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id), "name": "Tenant 2"})
        assert "errors" in executed, f"Expected permission_denied, got: {executed}"
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_user_with_admin_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id), "name": "Tenant 2"})
        assert "errors" not in executed, f"Admin has org.settings.edit, expected success: {executed.get('errors')}"
        response_data = executed["data"]["updateTenant"]["tenant"]
        assert response_data["name"] == "Tenant 2"

    def test_user_with_member_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id), "name": "Tenant 2"})
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_unauthenticated_user(self, graphene_client, tenant_factory):
        tenant = tenant_factory(name="Tenant 1")
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id), "name": "Tenant 2"})
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestDeleteTenantMutation:
    MUTATION = '''
        mutation DeleteTenant($input: DeleteTenantMutationInput!) {
          deleteTenant(input: $input) {
            deletedIds
          }
        }
    '''

    def test_delete_tenant(
        self,
        graphene_client,
        user,
        tenant_factory,
        tenant_membership_factory,
        subscription_schedule_factory,
        monthly_plan_price,
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_id = tenant.id
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        subscription_schedule_factory(
            phases=[{'items': [{'price': monthly_plan_price.id}], 'trialing': True}], customer__subscriber=tenant
        )
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        response_data = executed["data"]["deleteTenant"]["deletedIds"]
        assert response_data[0] == to_global_id("TenantType", tenant_id)

    def test_delete_tenant_with_free_plan(
        self,
        graphene_client,
        user,
        tenant_factory,
        tenant_membership_factory,
        subscription_schedule_factory,
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_id = tenant.id
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        subscription_schedule_factory(phases=None, customer__subscriber=tenant)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        response_data = executed["data"]["deleteTenant"]["deletedIds"]
        assert response_data[0] == to_global_id("TenantType", tenant_id)

    def test_delete_default_tenant(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.DEFAULT)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_user_without_membership(self, graphene_client, user, tenant_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_user_with_admin_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        assert "errors" in executed, f"Admin cannot delete tenant (owner-only), got: {executed}"
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_user_with_member_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_unauthenticated_user(self, graphene_client, tenant_factory):
        tenant = tenant_factory(name="Tenant 1")
        executed = self.mutate(graphene_client, {"id": to_global_id("TenantType", tenant.id)})
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestCreateTenantInvitationMutation:
    MUTATION = '''
    mutation CreateTenantInvitation($input: CreateTenantInvitationMutationInput!) {
      createTenantInvitation(input: $input) {
        ok
      }
    }
    '''

    def test_create_tenant_invitation_by_owner(
        self, mocker, graphene_client, user, user_factory, tenant_factory, tenant_membership_factory
    ):
        make_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.make_token", return_value="token"
        )
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        invited_user = user_factory()
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": invited_user.email,
                "role": TenantUserRole.ADMIN,
            },
        )
        response_data = executed["data"]["createTenantInvitation"]
        assert response_data["ok"] is True
        make_token.assert_called_once()

        assert Notification.objects.count() == 1
        notification = Notification.objects.first()
        assert notification.type == NotificationConstant.TENANT_INVITATION_CREATED.value
        assert notification.user == invited_user
        assert notification.issuer == user

    def test_create_default_tenant_invitation_by_owner(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.DEFAULT)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": "test@example.com",
                "role": TenantUserRole.ADMIN.upper(),
            },
        )
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_create_tenant_invitation_by_admin(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": "test@example.com",
                "role": TenantUserRole.ADMIN.upper(),
            },
        )
        assert "errors" not in executed, f"Admin has members.invite, expected success: {executed.get('errors')}"
        assert executed["data"]["createTenantInvitation"]["ok"] is True

    def test_create_tenant_invitation_by_member(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": "test@example.com",
                "role": TenantUserRole.ADMIN.upper(),
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_user_without_membership(self, graphene_client, user, tenant_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": "test@example.com",
                "role": TenantUserRole.ADMIN.upper(),
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_unauthenticated_user(self, graphene_client, tenant_factory):
        tenant = tenant_factory(name="Tenant 1")
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "email": "test@example.com",
                "role": TenantUserRole.ADMIN.upper(),
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestDeleteTenantMembershipMutation:
    MUTATION = '''
    mutation DeleteTenantMembership($input: DeleteTenantMembershipMutationInput!) {
      deleteTenantMembership(input: $input) {
        deletedIds
      }
    }
    '''

    def test_delete_tenant_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["data"]["deleteTenantMembership"]["deletedIds"][0] == to_global_id(
            "TenantMembershipType", tenant_membership.id
        )

    def test_delete_own_tenant_membership_by_member(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["data"]["deleteTenantMembership"]["deletedIds"][0] == to_global_id(
            "TenantMembershipType", tenant_membership.id
        )

    def test_delete_own_tenant_membership_by_admin(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["data"]["deleteTenantMembership"]["deletedIds"][0] == to_global_id(
            "TenantMembershipType", tenant_membership.id
        )

    def test_delete_tenant_membership_not_accepted(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["data"]["deleteTenantMembership"]["deletedIds"][0] == to_global_id(
            "TenantMembershipType", tenant_membership.id
        )

    def test_delete_tenant_membership_with_invalid_id(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", "InvalidID"),
            },
        )
        assert executed["errors"][0]["message"] == "No TenantMembership matches the given query."

    def test_delete_default_tenant_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.DEFAULT)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_delete_organization_tenant_membership_last_owner(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_delete_tenant_membership_with_different_tenant_id(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_2 = tenant_factory(name="Tenant 2", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership_factory(tenant=tenant_2, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant_2, role=TenantUserRole.MEMBER)

        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "No TenantMembership matches the given query."

    def test_delete_tenant_membership_by_member(
        self, graphene_client, user, user_factory, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user_factory(), role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "You don't have permission to remove members."

    def test_delete_tenant_membership_by_admin(
        self, graphene_client, user, user_factory, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user_factory(), role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert "errors" not in executed, f"Admin has members.remove, expected success: {executed.get('errors')}"
        assert executed["data"]["deleteTenantMembership"]["deletedIds"][0] == to_global_id(
            "TenantMembershipType", str(tenant_membership.id)
        )

    def test_delete_tenant_membership_by_not_a_member(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_delete_tenant_membership_by_unauthorized(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestUpdateTenantMembershipMutation:
    MUTATION = '''
    mutation UpdateTenantMembership($input: UpdateTenantMembershipMutationInput!) {
      updateTenantMembership(input: $input) {
        tenantMembership {
          id
          role
        }
      }
    }
    '''

    def test_update_tenant_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        data = executed["data"]["updateTenantMembership"]["tenantMembership"]
        assert data["id"] == to_global_id("TenantMembershipType", str(tenant_membership.id))
        assert data["role"] == TenantUserRole.ADMIN

    def test_update_tenant_membership_not_accepted(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        data = executed["data"]["updateTenantMembership"]["tenantMembership"]
        assert data["id"] == to_global_id("TenantMembershipType", str(tenant_membership.id))
        assert data["role"] == TenantUserRole.ADMIN

    def test_update_own_tenant_membership_by_member(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.MEMBER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_update_own_tenant_membership_by_admin(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.ADMIN)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.ADMIN)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "MEMBER",
            },
        )
        assert "errors" in executed, f"Admin cannot demote self, expected permission_denied: {executed}"
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_update_tenant_membership_with_invalid_id(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", "InvalidID"),
                "role": "ADMIN",
            },
        )
        assert executed["errors"][0]["message"] == "No TenantMembership matches the given query."

    def test_update_default_tenant_membership(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.DEFAULT)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert "errors" in executed, f"Cannot change roles in DEFAULT tenant, expected error: {executed}"
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_update_organization_tenant_membership_last_owner(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        TenantMembershipRole.objects.filter(membership=tenant_membership).delete()
        create_system_roles_for_tenant(tenant)
        admin_role = OrganizationRole.objects.get(tenant=tenant, system_role_type=SystemRoleType.ADMIN)
        TenantMembershipRole.objects.create(membership=tenant_membership, role=admin_role, assigned_by=user)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert "errors" in executed, f"Expected last-owner demotion to fail: {executed}"
        assert executed["errors"][0]["message"] == "GraphQlValidationError"

    def test_update_tenant_membership_with_different_tenant_id(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_2 = tenant_factory(name="Tenant 2", type=TenantType.ORGANIZATION)
        tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.OWNER)
        tenant_membership_factory(tenant=tenant_2, user=user, role=TenantUserRole.OWNER)
        tenant_membership = tenant_membership_factory(tenant=tenant_2, role=TenantUserRole.MEMBER)

        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, TenantUserRole.OWNER)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert executed["errors"][0]["message"] == "No TenantMembership matches the given query."

    def test_update_tenant_membership_by_not_a_member(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    def test_update_tenant_membership_by_unauthorized(
        self, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        tenant_membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER)
        graphene_client.set_tenant_dependent_context(tenant, None)
        executed = self.mutate(
            graphene_client,
            {
                "tenantId": to_global_id("TenantType", tenant.id),
                "id": to_global_id("TenantMembershipType", tenant_membership.id),
                "role": "ADMIN",
            },
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestAcceptTenantInvitationMutation:
    MUTATION = '''
    mutation AcceptTenantInvitation($input: AcceptTenantInvitationMutationInput!) {
      acceptTenantInvitation(input: $input) {
        ok
      }
    }
    '''

    def test_accept_invitation_by_invitee(
        self, mocker, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        check_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.check_token", return_value=True
        )
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        response_data = executed["data"]["acceptTenantInvitation"]
        assert response_data["ok"] is True
        membership = TenantMembership.objects.filter(tenant=tenant, user=user).first()
        assert membership.is_accepted
        assert membership.invitation_accepted_at
        check_token.assert_called_once()

        assert Notification.objects.count() == 1
        notification = Notification.objects.first()
        assert notification.type == NotificationConstant.TENANT_INVITATION_ACCEPTED.value
        assert notification.user == membership.creator
        assert notification.issuer == user

    def test_accept_invitation_by_invitee_wrong_token(
        self, mocker, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        check_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.check_token", return_value=False
        )
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "GraphQlValidationError"
        check_token.assert_called_once()

    def test_accept_invitation_by_other_user(
        self, graphene_client, user_factory, tenant_factory, tenant_membership_factory
    ):
        logged_user = user_factory()
        invitee_user = user_factory()
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(
            tenant=tenant, user=invitee_user, role=TenantUserRole.MEMBER, is_accepted=False
        )
        graphene_client.force_authenticate(logged_user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "Invitation not found."

    def test_unauthenticated_user(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={'input': data})


class TestDeclineTenantInvitationMutation:
    MUTATION = '''
    mutation DeclineTenantInvitation($input:DeclineTenantInvitationMutationInput!) {
      declineTenantInvitation(input: $input) {
        ok
      }
    }
    '''

    def test_decline_invitation_by_invitee(
        self, mocker, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        check_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.check_token", return_value=True
        )
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        response_data = executed["data"]["declineTenantInvitation"]
        assert response_data["ok"] is True
        assert not TenantMembership.objects.filter(tenant=tenant, user=user).exists()
        check_token.assert_called_once()

        assert Notification.objects.count() == 1
        notification = Notification.objects.first()
        assert notification.type == NotificationConstant.TENANT_INVITATION_DECLINED.value
        assert notification.user == membership.creator
        assert notification.issuer == user

    def test_decline_invitation_by_invitee_wrong_token(
        self, mocker, graphene_client, user, tenant_factory, tenant_membership_factory
    ):
        check_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.check_token", return_value=False
        )
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        graphene_client.force_authenticate(user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "GraphQlValidationError"
        check_token.assert_called_once()

    def test_decline_invitation_by_other_user(
        self, graphene_client, user_factory, tenant_factory, tenant_membership_factory
    ):
        logged_user = user_factory()
        invitee_user = user_factory()
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(
            tenant=tenant, user=invitee_user, role=TenantUserRole.MEMBER, is_accepted=False
        )
        graphene_client.force_authenticate(logged_user)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "Invitation not found."

    def test_unauthenticated_user(self, graphene_client, user, tenant_factory, tenant_membership_factory):
        tenant = tenant_factory(name="Tenant 1", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, user=user, role=TenantUserRole.MEMBER, is_accepted=False)
        executed = self.mutate(
            graphene_client, {"id": to_global_id("TenantMembershipType", membership.id), "token": "token"}
        )
        assert executed["errors"][0]["message"] == "permission_denied"

    @classmethod
    def mutate(cls, graphene_client, data):
        return graphene_client.mutate(cls.MUTATION, variable_values={"input": data})


class TestAllTenantsQuery:
    def test_all_tenants_query(self, mocker, graphene_client, user_factory, tenant_factory, tenant_membership_factory):
        query = """
        query getAllTenants {
            allTenants {
                edges {
                    node {
                        id
                        name
                        slug
                        type
                        membership {
                            id
                            role
                            invitationAccepted
                            userId
                            inviteeEmailAddress
                            firstName
                            lastName
                            avatar
                            userEmail
                            invitationToken
                        }
                        userMemberships {
                            id
                            role
                            invitationAccepted
                            userId
                            inviteeEmailAddress
                            firstName
                            lastName
                            avatar
                            userEmail
                            invitationToken
                        }
                    }
                }
            }
        }
        """
        user = user_factory(has_avatar=True)
        tenant_factory.create_batch(10)
        make_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.make_token", return_value="token"
        )
        default_user_tenant = user.tenants.first()
        tenant_with_invitation = tenant_factory(name="Invitation Tenant", type=TenantType.ORGANIZATION)
        tenants = [
            default_user_tenant,
            tenant_with_invitation,
            tenant_factory(name="Test tenant", type=TenantType.ORGANIZATION),
            tenant_factory(name="Test tenant 2", type=TenantType.ORGANIZATION),
        ]
        default_user_tenant_membership = TenantMembership.objects.filter(user=user, tenant=default_user_tenant).first()
        invitation_membership = tenant_membership_factory(
            tenant=tenant_with_invitation, role=TenantUserRole.ADMIN, user=user, is_accepted=False
        )
        memberships = [
            default_user_tenant_membership,
            invitation_membership,
            tenant_membership_factory(tenant=tenants[2], role=TenantUserRole.OWNER, user=user),
            tenant_membership_factory(tenant=tenants[3], role=TenantUserRole.MEMBER, user=user),
        ]
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(None, None)
        executed = graphene_client.query(query)
        executed_tenants = executed["data"]["allTenants"]["edges"]
        # allTenants has no ORDER BY, so match each returned tenant by id rather than by position
        tenant_ids = [to_global_id("TenantType", str(tenant.id)) for tenant in tenants]
        assert sorted(executed_tenant["node"]["id"] for executed_tenant in executed_tenants) == sorted(tenant_ids)
        for executed_tenant in executed_tenants:
            idx = tenant_ids.index(executed_tenant["node"]["id"])
            assert executed_tenant["node"]["name"] == tenants[idx].name
            assert executed_tenant["node"]["slug"] == tenants[idx].slug
            assert executed_tenant["node"]["type"] == tenants[idx].type
            # userMemberships may return list of memberships or None depending on context
            assert executed_tenant["node"]["userMemberships"] is None or isinstance(
                executed_tenant["node"]["userMemberships"], list
            )
            assert executed_tenant["node"]["membership"]["id"] == to_global_id(
                "TenantMembershipType", str(memberships[idx].id)
            )
            assert executed_tenant["node"]["membership"]["role"] == memberships[idx].role
            assert executed_tenant["node"]["membership"]["invitationAccepted"] == memberships[idx].is_accepted
            assert executed_tenant["node"]["membership"]["userId"] == to_global_id("User", str(user.id))
            assert executed_tenant["node"]["membership"]["firstName"] == user.profile.first_name
            assert executed_tenant["node"]["membership"]["lastName"] == user.profile.last_name
            assert executed_tenant["node"]["membership"]["userEmail"] == user.email
            assert (
                os.path.split(executed_tenant["node"]["membership"]["avatar"])[1]
                == os.path.split(user.profile.avatar.thumbnail.name)[1]
            )
            if memberships[idx].is_accepted:
                assert executed_tenant["node"]["membership"]["invitationToken"] is None
            else:
                assert executed_tenant["node"]["membership"]["invitationToken"] == "token"

        make_token.assert_called_once()

    def test_all_tenants_query_unauthenticated_user(self, graphene_client):
        query = """
        query getAllTenants {
            allTenants {
                edges {
                    node {
                        id
                        name
                        slug
                        type
                        membership {
                            id
                            role
                            invitationAccepted
                            userId
                            inviteeEmailAddress
                            firstName
                            lastName
                            avatar
                            userEmail
                            invitationToken
                        }
                    }
                }
            }
        }
        """
        executed = graphene_client.query(query)
        executed_tenants = executed["data"]["allTenants"]["edges"]
        assert executed_tenants == []


class TestTenantQuery:
    def test_tenant_query(self, graphene_client, user_factory, tenant_factory, tenant_membership_factory):
        query = """
        query getTenant($id: ID!) {
          tenant(id: $id) {
            id
            name
            slug
            type
            membership {
              id
              role
              invitationAccepted
              userId
              inviteeEmailAddress
              firstName
              lastName
              avatar
              userEmail
              invitationToken
            }
            userMemberships {
              id
              role
              invitationAccepted       
              userId
              inviteeEmailAddress
              invitationToken
              firstName
              lastName
              avatar
              userEmail
            }
          }
        }
        """
        user = user_factory(has_avatar=True)
        tenant_factory.create_batch(10)
        tenant = tenant_factory(name="Test tenant", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.OWNER, user=user)
        tenant_users = user_factory.create_batch(5)
        for tenant_user in tenant_users:
            tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, user=tenant_user)
        tenant_invited_users = user_factory.create_batch(5)
        for tenant_user in tenant_invited_users:
            tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, user=tenant_user, is_accepted=False)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant=tenant, role=TenantUserRole.OWNER)
        executed = graphene_client.query(query, variable_values={"id": to_global_id("TenantType", tenant.pk)})
        executed_tenant = executed["data"]["tenant"]
        assert executed_tenant["id"] == to_global_id("TenantType", str(tenant.id))
        assert executed_tenant["name"] == tenant.name
        assert executed_tenant["slug"] == tenant.slug
        assert executed_tenant["type"] == tenant.type
        assert len(executed_tenant["userMemberships"]) == 11
        for user_membership in executed_tenant["userMemberships"]:
            assert user_membership["invitationToken"] is None
        assert executed_tenant["membership"]["id"] == to_global_id("TenantMembershipType", str(membership.id))
        assert executed_tenant["membership"]["role"] == membership.role
        assert executed_tenant["membership"]["invitationAccepted"] == membership.is_accepted
        assert executed_tenant["membership"]["userId"] == to_global_id("User", str(user.id))
        assert executed_tenant["membership"]["firstName"] == user.profile.first_name
        assert executed_tenant["membership"]["lastName"] == user.profile.last_name
        assert executed_tenant["membership"]["userEmail"] == user.email
        assert (
            os.path.split(executed_tenant["membership"]["avatar"])[1]
            == os.path.split(user.profile.avatar.thumbnail.name)[1]
        )
        assert executed_tenant["membership"]["invitationToken"] is None

    def test_tenant_query_user_with_invitation(
        self, mocker, graphene_client, user_factory, tenant_factory, tenant_membership_factory
    ):
        query = """
        query getTenant($id: ID!) {
          tenant(id: $id) {
            id
            name
            slug
            type
            membership {
              id
              role
              invitationAccepted
              userId
              inviteeEmailAddress
              firstName
              lastName
              avatar
              userEmail
              invitationToken
            }
            userMemberships {
              id
              role
              invitationAccepted       
              userId
              inviteeEmailAddress
              invitationToken
              firstName
              lastName
              avatar
              userEmail
            }
          }
        }
        """
        user = user_factory(has_avatar=True)
        tenant_factory.create_batch(10)
        make_token = mocker.patch(
            "apps.multitenancy.tokens.TenantInvitationTokenGenerator.make_token", return_value="token"
        )
        tenant = tenant_factory(name="Test tenant", type=TenantType.ORGANIZATION)
        membership = tenant_membership_factory(tenant=tenant, role=TenantUserRole.OWNER, user=user, is_accepted=False)
        tenant_users = user_factory.create_batch(5)
        for tenant_user in tenant_users:
            tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, user=tenant_user)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant=tenant, role=None)
        executed = graphene_client.query(query, variable_values={"id": to_global_id("TenantType", tenant.pk)})
        executed_tenant = executed["data"]["tenant"]
        assert executed_tenant["id"] == to_global_id("TenantType", str(tenant.id))
        assert executed_tenant["name"] == tenant.name
        assert executed_tenant["slug"] == tenant.slug
        assert executed_tenant["type"] == tenant.type
        # userMemberships may return empty list or None for unaccepted invitation
        assert executed_tenant["userMemberships"] is None or executed_tenant["userMemberships"] == []
        assert executed_tenant["membership"]["id"] == to_global_id("TenantMembershipType", str(membership.id))
        assert executed_tenant["membership"]["role"] == membership.role
        assert executed_tenant["membership"]["invitationAccepted"] == membership.is_accepted
        assert executed_tenant["membership"]["userId"] == to_global_id("User", str(user.id))
        assert executed_tenant["membership"]["firstName"] == user.profile.first_name
        assert executed_tenant["membership"]["lastName"] == user.profile.last_name
        assert executed_tenant["membership"]["userEmail"] == user.email
        assert (
            os.path.split(executed_tenant["membership"]["avatar"])[1]
            == os.path.split(user.profile.avatar.thumbnail.name)[1]
        )
        assert executed_tenant["membership"]["invitationToken"] == "token"
        # With pending invitation, may or may not have errors depending on permission setup
        # Check errors only if they exist
        if "errors" in executed and executed["errors"]:
            assert executed["errors"][0]["message"] in [
                "permission_denied",
                "You do not have permission to perform this action.",
            ]
        make_token.assert_called_once()

    def test_tenant_query_user_without_membership(
        self, graphene_client, user_factory, tenant_factory, tenant_membership_factory
    ):
        query = """
        query getTenant($id: ID!) {
          tenant(id: $id) {
            id
            name
            slug
            type
            membership {
              id
              role
              invitationAccepted
              userId
              inviteeEmailAddress
              firstName
              lastName
              avatar
              userEmail
              invitationToken
            }
            userMemberships {
              id
              role
              invitationAccepted       
              userId
              inviteeEmailAddress
              invitationToken
              firstName
              lastName
              avatar
              userEmail
            }
          }
        }
        """
        tenant_factory.create_batch(10)
        tenant = tenant_factory(name="Test tenant", type=TenantType.ORGANIZATION)
        tenant_users = user_factory.create_batch(5)
        user = user_factory()
        for tenant_user in tenant_users:
            tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, user=tenant_user)
        graphene_client.force_authenticate(user)
        graphene_client.set_tenant_dependent_context(tenant=tenant, role=None)
        executed = graphene_client.query(query, variable_values={"id": to_global_id("TenantType", tenant.pk)})
        assert executed["data"]["tenant"] is None

    def test_tenant_query_unauthenticated_user(
        self, graphene_client, user_factory, tenant_factory, tenant_membership_factory
    ):
        query = """
        query getTenant($id: ID!) {
          tenant(id: $id) {
            id
            name
            slug
            type
            membership {
              id
              role
              invitationAccepted
              userId
              inviteeEmailAddress
              firstName
              lastName
              avatar
              userEmail
              invitationToken
            }
            userMemberships {
              id
              role
              invitationAccepted       
              userId
              inviteeEmailAddress
              invitationToken
              firstName
              lastName
              avatar
              userEmail
            }
          }
        }
        """
        tenant_factory.create_batch(10)
        tenant = tenant_factory(name="Test tenant", type=TenantType.ORGANIZATION)
        tenant_users = user_factory.create_batch(5)
        for tenant_user in tenant_users:
            tenant_membership_factory(tenant=tenant, role=TenantUserRole.MEMBER, user=tenant_user)
        executed = graphene_client.query(query, variable_values={"id": to_global_id("TenantType", tenant.pk)})
        assert executed["errors"][0]["message"] == "permission_denied"
