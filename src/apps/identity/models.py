import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import TimeStampedModel


class User(AbstractUser):
    """Usuario autenticable de ALMA, preparado para integraciones institucionales."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField("correo electrónico", unique=True)

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["last_name", "first_name", "username"]

    @property
    def display_name(self) -> str:
        return self.get_full_name().strip() or self.username


class UserRole(TimeStampedModel):
    class Role(models.TextChoices):
        PLATFORM_ADMIN = "PLATFORM_ADMIN", "Administrador de plataforma"
        TH_HEAD = "TH_HEAD", "Jefatura de Talento Humano"
        STAFF = "STAFF", "Personal responsable"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        related_name="alma_roles",
        on_delete=models.CASCADE,
    )
    role = models.CharField("rol", max_length=30, choices=Role.choices)
    is_active = models.BooleanField("activo", default=True)
    valid_from = models.DateField("inicio", null=True, blank=True)
    valid_until = models.DateField("fin", null=True, blank=True)

    class Meta:
        verbose_name = "rol de usuario"
        verbose_name_plural = "roles de usuario"
        ordering = ["user__username", "role"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                name="identity_unique_user_role",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.get_role_display()}"
