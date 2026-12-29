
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

    User.Role.ADMIN: [
        "dashboard.view",
        "user.view",
        "merchant.view",
        "merchant.approve",
        "product.view",
        "order.view",
        "report.view",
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
            "route": "/settings/profile",
            "permission": "settings.view",
        },
    ],
}


def get_user_permissions(user):
    return ROLE_PERMISSIONS.get(user.role, [])


def get_user_menus(user):
    permissions = get_user_permissions(user)

    return [
        menu
        for menu in ROLE_MENUS.get(user.role, [])
        if menu["permission"] in permissions
    ]
