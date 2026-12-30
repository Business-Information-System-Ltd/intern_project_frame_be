
from .models import User


ROLE_PERMISSIONS = {
    User.Role.CUSTOMER: [
        "recent_order.view",
        "product_list.view",
        "add_to_cart.view",
        "settings.view",
    ],

    User.Role.MERCHANT: [
        "dashboard.view",
        "customer_order.view",
        "products.view",
        "settings.view",
    ],

    # Normal Admin
    User.Role.ADMIN: [
        "dashboard.view",
        "user.view",
        "user.manage",
        "merchant.view",
        "merchant.manage",
        "merchant.approve",
        "shop.view",
        "shop.manage",
        "product.view",
        "order.view",
        "payment.view",
        "report.view",
        "analytics.view",
        "activity_log.view",
        "settings.view",
    ],
}


ROLE_MENUS = {
    User.Role.CUSTOMER: [
        {
            "key": "product_list",
            "label": "Product List",
            "route": "/customer/product",
            "permission": "product_list.view",
        },
        {
            "key": "recent_order",
            "label": "Recent Order",
            "route": "/customer/recent_order",
            "permission": "recent_order.view",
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
            "route": "/settings/profile",
            "permission": "settings.view",
        },
    ],

    User.Role.MERCHANT: [
        {
            "key": "dashboard",
            "label": "Dashboard",
            "route": "/merchant/dashboard",
            "permission": "dashboard.view",
        },
        {
            "key": "customer_order",
            "label": "Customer Orders",
            "route": "/merchant/customer-orders",
            "permission": "customer_order.view",
        },
        {
            "key": "product",
            "label": "Products",
            "route": "/merchant/products",
            "permission": "products.view",
        },
        {
            "key": "settings",
            "label": "Settings",
            "route": "/merchant/profile",
            "permission": "settings.view",
        },
    ],

    User.Role.ADMIN: [
        {
            "key": "dashboard",
            "label": "Dashboard",
            "route": "/admin/dashboard",
            "permission": "dashboard.view",
        },
        {
            "key": "users",
            "label": "Users",
            "route": "/admin/users",
            "permission": "user.view",
        },
        {
            "key": "merchants",
            "label": "Merchants",
            "route": "/admin/merchants",
            "permission": "merchant.view",
        },
        {
            "key": "shops",
            "label": "Shops",
            "route": "/admin/shops",
            "permission": "shop.view",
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
            "key": "payments",
            "label": "Payments",
            "route": "/admin/payments",
            "permission": "payment.view",
        },
        {
            "key": "reports",
            "label": "Reports",
            "route": "/admin/reports",
            "permission": "report.view",
        },
        {
            "key": "analytics",
            "label": "Analytics",
            "route": "/admin/analytics",
            "permission": "analytics.view",
        },
        {
            "key": "activity_logs",
            "label": "Activity Logs",
            "route": "/admin/activity-logs",
            "permission": "activity_log.view",
        },
        {
            "key": "settings",
            "label": "Settings",
            "route": "/settings/profile",
            "permission": "settings.view",
        },
        {
            "key": "admin_management",
            "label": "Admin Management",
            "route": "/superadmin/admin-management",
            "permission": "admin.manage",
        },
        {
            "key": "admin_approval",
            "label": "Admin Approval",
            "route": "/superadmin/admin-approval",
            "permission": "admin.approve",
        },
        {
            "key": "superadmin_management",
            "label": "Superadmin Management",
            "route": "/superadmin/management",
            "permission": "superadmin.manage",
        },
        {
            "key": "system_settings",
            "label": "System Settings",
            "route": "/superadmin/system-settings",
            "permission": "system_settings.view",
        },
    ],
}


def get_user_permissions(user):
    if user.role == User.Role.ADMIN:
        permissions = ROLE_PERMISSIONS.get(user.role, [])

        if user.is_superuser:
            return permissions + [
                "admin.view",
                "admin.manage",
                "admin.approve",
                "superadmin.manage",
                "system_settings.view",
                "system_settings.manage",
            ]

        return permissions

    return ROLE_PERMISSIONS.get(user.role, [])


def get_user_menus(user):
    permissions = get_user_permissions(user)

    return [
        menu
        for menu in ROLE_MENUS.get(user.role, [])
        if menu["permission"] in permissions
    ]
