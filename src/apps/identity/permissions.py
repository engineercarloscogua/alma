"""Reglas de autorización reutilizables por los módulos de negocio."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.organization.models import Actor

from .models import UserRole


def has_active_role(user, role: str) -> bool:
    if not user.is_authenticated:
        return False
    today = timezone.localdate()
    return (
        user.alma_roles.filter(
            role=role,
            is_active=True,
        )
        .filter(
            Q(valid_from__isnull=True) | Q(valid_from__lte=today),
            Q(valid_until__isnull=True) | Q(valid_until__gte=today),
        )
        .exists()
    )


def user_actor(user) -> Actor | None:
    if not user.is_authenticated:
        return None
    try:
        return user.actor
    except Actor.DoesNotExist:
        return None


def is_platform_admin(user) -> bool:
    return bool(
        user.is_authenticated
        and (user.is_superuser or has_active_role(user, UserRole.Role.PLATFORM_ADMIN))
    )


def is_th_head(user) -> bool:
    if not user.is_authenticated:
        return False
    actor = user_actor(user)
    return has_active_role(user, UserRole.Role.TH_HEAD) or bool(
        actor and actor.is_active and actor.relationship == Actor.Relationship.HEAD
    )


def can_manage_planning(user) -> bool:
    return is_platform_admin(user) or is_th_head(user)
