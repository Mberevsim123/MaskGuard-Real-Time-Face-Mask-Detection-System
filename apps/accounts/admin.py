from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class MaskGuardUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_active", "notify_on_alert")
    list_filter = ("role", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("MaskGuard", {"fields": ("role", "organization", "phone", "notify_on_alert")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (None, {"fields": ("email", "role")}),
    )
