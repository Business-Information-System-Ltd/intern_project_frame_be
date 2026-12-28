
from rest_framework.permissions import BasePermission

from .models import User


# ==========================================================
# 1. PORTAL ROLE CONFIGURATION
# ==========================================================

PORTAL_ROLE_CONFIG = {

    # ------------------------------------------------------
    # CUSTOMER
    # ------------------------------------------------------

    User.Role.CUSTOMER: {
        "menus": [
            {
                "key": "dashboard",
                "label": "Dashboard",
                "route": "/customer/dashboard",
                "permission": "dashboard.view",
            },
            {
                "key": "product_list",
                "label": "Product List",
                "route": "/customer/products",
                "permission": "product_list.view",
            },
            {
                "key": "add_to_cart",
                "label": "Add to Cart",
                "route": "/customer/cart",
                "permission": "add_to_cart.view",
            },
            {
                "key": "settings",
                "label": "Settings",
                "route": "/settings",
                "permission": "settings.view",
            },
        ],

        "permissions": [
            "dashboard.view",
            "product_list.view",
            "add_to_cart.view",
            "settings.view",
        ],
    },


    # ------------------------------------------------------
    # MERCHANT
    # ------------------------------------------------------

    User.Role.MERCHANT: {
        "menus": [
            {
                "key": "dashboard",
                "label": "Dashboard",
                "route": "/merchant/dashboard",
                "permission": "dashboard.view",
            },
            {
                "key": "customer_order",
                "label": "Customer Order",
                "route": "/merchant/customer-orders",
                "permission": "customer_order.view",
            },
            {
                "key": "product",
                "label": "Products",
                "route": "/merchant/products",
                "permission": "product.view",
            },
            {
                "key": "settings",
                "label": "Settings",
                "route": "/settings",
                "permission": "settings.view",
            },
        ],

        "permissions": [
            "dashboard.view",
            "customer_order.view",
            "product.view",
            "settings.view",
        ],
    },


    # ------------------------------------------------------
    # ADMIN
    # ------------------------------------------------------

    User.Role.ADMIN: {
        "menus": [
            {
                "key": "dashboard",
                "label": "Dashboard",
                "route": "/admin/dashboard",
                "permission": "dashboard.view",
            },
            {
                "key": "users",
                "label": "User Management",
                "route": "/admin/users",
                "permission": "user.view",
            },
            {
                "key": "merchants",
                "label": "Merchant Management",
                "route": "/admin/merchants",
                "permission": "merchant.view",
            },
            {
                "key": "products",
                "label": "Products",
                "route": "/admin/products",
                "permission": "product.view",
            },
            {
                "key": "orders",
                "label": "Orders",
                "route": "/admin/orders",
                "permission": "order.view",
            },
            {
                "key": "reports",
                "label": "Reports",
                "route": "/admin/reports",
                "permission": "report.view",
            },
            {
                "key": "settings",
                "label": "Settings",
                "route": "/settings",
                "permission": "settings.view",
            },
        ],

        "permissions": [
            "dashboard.view",

            "user.view",

            "merchant.view",
            "merchant.approve",

            "product.view",

            "order.view",

            "report.view",

            "settings.view",
        ],
    },
}


# ==========================================================
# 2. COMMON PERMISSION HELPERS
# ==========================================================

def get_role_config(user):
    """
    Return the menu and permission configuration
    for the authenticated user's role.
    """

    if not getattr(user, "is_authenticated", False):
        return None

    return PORTAL_ROLE_CONFIG.get(user.role)


def get_user_permissions(user):
    """
    Return permissions assigned to the user's role.
    """

    role_config = get_role_config(user)

    if not role_config:
        return []

    return role_config.get("permissions", [])


def get_user_menus(user):
    """
    Return menu configuration assigned to the user's role.
    """

    role_config = get_role_config(user)

    if not role_config:
        return []

    return role_config.get("menus", [])


def has_role_permission(user, permission):
    """
    Check whether the user has a specific permission.
    """

    permissions = get_user_permissions(user)

    return (
        "*" in permissions
        or permission in permissions
    )


# ==========================================================
# 3. PORTAL AUTHENTICATION PERMISSIONS
# ==========================================================

class IsPortalUser(BasePermission):
    """
    Allow authenticated Customer, Merchant, and Admin accounts.
    """

    message = "Portal authentication is required."

    def has_permission(self, request, view):

        user = request.user

        return (
            getattr(user, "is_authenticated", False)
            and user.role in PORTAL_ROLE_CONFIG
        )


class IsMerchant(BasePermission):
    """
    Allow Merchant accounts only.
    """

    message = "Merchant permission is required."

    def has_permission(self, request, view):

        return (
            getattr(request.user, "is_authenticated", False)
            and request.user.role == User.Role.MERCHANT
        )


class IsCustomer(BasePermission):
    """
    Allow Customer accounts only.
    """

    message = "Customer permission is required."

    def has_permission(self, request, view):

        return (
            getattr(request.user, "is_authenticated", False)
            and request.user.role == User.Role.CUSTOMER
        )


class IsAdmin(BasePermission):
    """
    Allow Admin accounts only.
    """

    message = "Admin permission is required."

    def has_permission(self, request, view):

        return (
            getattr(request.user, "is_authenticated", False)
            and request.user.role == User.Role.ADMIN
        )


# ==========================================================
# 4. DYNAMIC PORTAL PERMISSION
# ==========================================================

class HasPortalPermission(BasePermission):
    """
    Check individual permission based on the user's role.

    Example:

        required_permission = "product.view"

    Or:

        permission_map = {
            "list": "product.view",
            "retrieve": "product.view",
            "create": "product.create",
            "update": "product.update",
            "destroy": "product.delete",
        }
    """

    message = "You do not have permission to perform this action."

    def has_permission(self, request, view):

        user = request.user

        if not getattr(user, "is_authenticated", False):
            return False

        if user.role not in PORTAL_ROLE_CONFIG:
            return False

        permission = getattr(view, "required_permission", None)

        if not permission:

            action = getattr(view, "action", None)

            permission_map = getattr(view, "permission_map", {})

            permission = permission_map.get(action)

        if not permission:
            return False

        return has_role_permission(user, permission)
