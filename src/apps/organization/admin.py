from django.contrib import admin

from .models import Actor, ActorAlias, Engagement, TeamProfile


class ActorAliasInline(admin.TabularInline):
    model = ActorAlias
    extra = 0


class EngagementInline(admin.TabularInline):
    model = Engagement
    extra = 0


@admin.register(Actor)
class ActorAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "relationship", "is_active", "user")
    list_filter = ("kind", "relationship", "is_active")
    search_fields = ("name", "display_label", "aliases__label")
    readonly_fields = ("normalized_name",)
    inlines = (ActorAliasInline, EngagementInline)


@admin.register(TeamProfile)
class TeamProfileAdmin(admin.ModelAdmin):
    list_display = ("actor", "primary_macroprocess", "effective_year")
    list_filter = ("effective_year",)
    search_fields = ("actor__name", "responsibility_summary", "primary_macroprocess")


@admin.register(Engagement)
class EngagementAdmin(admin.ModelAdmin):
    list_display = (
        "actor",
        "relationship",
        "effective_year",
        "status",
        "valid_from",
        "valid_until",
    )
    list_filter = ("relationship", "effective_year", "status")
    search_fields = ("actor__name", "role_title", "source_reference")
