from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth import views as auth_views
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from apps.core.permissions import admin_required

from . import throttle
from .forms import ProfileForm, RegisterForm, StyledAuthenticationForm

User = get_user_model()


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledAuthenticationForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")
        if throttle.is_locked(request, username):
            messages.error(request, "Too many failed sign-in attempts. Wait five minutes and try again.")
            return self.get(request, *args, **kwargs)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle.clear(self.request, form.cleaned_data.get("username", ""))
        return super().form_valid(form)

    def form_invalid(self, form):
        throttle.record_failure(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for field in form.fields.values():
            field.widget.attrs.setdefault("class", "input")
        return form

    def form_valid(self, form):
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")
    if not settings.ALLOW_REGISTRATION:
        messages.error(request, "Self-registration is disabled. Ask an administrator for an account.")
        return redirect("accounts:login")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome, {user.display_name}. Your account is ready.")
        return redirect("dashboard:index")
    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    from django.contrib.auth import logout

    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("accounts:login")


def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@admin_required
def user_list(request):
    users = User.objects.order_by("username")
    return render(request, "accounts/user_list.html", {"users": users, "roles": User.Role.choices})


@admin_required
@require_POST
def user_update(request, pk):
    target = get_object_or_404(User, pk=pk)
    role = request.POST.get("role")
    is_active = request.POST.get("is_active") == "on"
    if target.pk == request.user.pk:
        messages.error(request, "You cannot change your own role or deactivate yourself.")
        return redirect("accounts:user_list")
    if role in dict(User.Role.choices):
        target.role = role
    target.is_active = is_active
    target.save()
    messages.success(request, f"Updated {target.username}.")
    return redirect("accounts:user_list")
