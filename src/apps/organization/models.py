from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel
from apps.core.text import normalize_key


class Actor(TimeStampedModel):
    class Kind(models.TextChoices):
        PERSON = "PERSON", "Persona"
        VACANT_POSITION = "VACANT_POSITION", "Cargo sin cobertura"
        ORGANIZATIONAL = "ORGANIZATIONAL", "Rol, dependencia o colectivo"

    class Relationship(models.TextChoices):
        HEAD = "HEAD", "Jefatura"
        STAFF = "STAFF", "Personal de planta"
        CONTRACTOR = "CONTRACTOR", "Contratista"
        UNASSIGNED = "UNASSIGNED", "Cobertura pendiente"
        OTHER = "OTHER", "Otro actor"

    name = models.CharField("nombre canónico", max_length=255)
    display_label = models.CharField("etiqueta de origen", max_length=500, blank=True)
    normalized_name = models.CharField(max_length=255, db_index=True, editable=False)
    kind = models.CharField("tipo de actor", max_length=30, choices=Kind.choices)
    relationship = models.CharField(
        "tipo de vinculación",
        max_length=20,
        choices=Relationship.choices,
        default=Relationship.OTHER,
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        related_name="actor",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    is_active = models.BooleanField("activo", default=True)

    class Meta:
        verbose_name = "actor"
        verbose_name_plural = "actores"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "normalized_name"],
                name="organization_unique_actor_kind_name",
            )
        ]

    def save(self, *args, **kwargs):
        self.normalized_name = normalize_key(self.name)
        if not self.display_label:
            self.display_label = self.name
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class ActorAlias(TimeStampedModel):
    actor = models.ForeignKey(
        Actor,
        verbose_name="actor",
        related_name="aliases",
        on_delete=models.CASCADE,
    )
    label = models.CharField("alias", max_length=500)
    normalized_label = models.CharField(
        "alias normalizado",
        max_length=500,
        unique=True,
        editable=False,
    )

    class Meta:
        verbose_name = "alias de actor"
        verbose_name_plural = "alias de actores"
        ordering = ["label"]

    def save(self, *args, **kwargs):
        self.normalized_label = normalize_key(self.label)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.label


class TeamProfile(TimeStampedModel):
    actor = models.ForeignKey(
        Actor,
        verbose_name="actor",
        related_name="team_profiles",
        on_delete=models.CASCADE,
    )
    responsibility_summary = models.TextField("responsabilidad macro")
    control_restriction = models.TextField("control o restricción")
    primary_macroprocess = models.CharField("macroproceso principal", max_length=255)
    effective_year = models.PositiveSmallIntegerField("vigencia")

    class Meta:
        verbose_name = "perfil del equipo"
        verbose_name_plural = "perfiles del equipo"
        ordering = ["actor__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "effective_year"],
                name="organization_unique_team_profile_year",
            )
        ]

    def __str__(self) -> str:
        return f"{self.actor} ({self.effective_year})"


class Engagement(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Por validar"
        ACTIVE = "ACTIVE", "Vigente"
        CLOSED = "CLOSED", "Finalizada"

    actor = models.ForeignKey(
        Actor,
        verbose_name="actor",
        related_name="engagements",
        on_delete=models.PROTECT,
    )
    effective_year = models.PositiveSmallIntegerField("vigencia")
    relationship = models.CharField(
        "tipo de vinculación",
        max_length=20,
        choices=Actor.Relationship.choices,
    )
    role_title = models.CharField("rol o cargo", max_length=500, blank=True)
    valid_from = models.DateField("inicio", null=True, blank=True)
    valid_until = models.DateField("fin", null=True, blank=True)
    source_reference = models.CharField("referencia de origen", max_length=500, blank=True)
    status = models.CharField(
        "estado",
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    class Meta:
        verbose_name = "vinculación"
        verbose_name_plural = "vinculaciones"
        ordering = ["-effective_year", "actor__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "effective_year", "relationship"],
                name="organization_unique_engagement_year_type",
            )
        ]

    def __str__(self) -> str:
        return f"{self.actor} - {self.get_relationship_display()} ({self.effective_year})"
