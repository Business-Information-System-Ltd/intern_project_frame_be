from django.contrib import admin

# Register your models here.
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Project information", {
            "fields": ("user_id", "full_name", "phone", "address", "role"),
        }),
    )
    readonly_fields = ("user_id",)
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("Project information", {
            "fields": ("email", "full_name", "role"),
        }),
    )