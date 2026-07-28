from django import forms

from apps.identity.permissions import can_manage_planning, user_actor
from apps.organization.models import Actor
from apps.planning.models import ReportingPeriod

from .models import PeriodicReportSnapshot


class DateInput(forms.DateInput):
    input_type = "date"


class ReportGenerationForm(forms.Form):
    period = forms.ModelChoiceField(
        label="Periodo del informe",
        queryset=ReportingPeriod.objects.none(),
    )
    cutoff_date = forms.DateField(label="Fecha de corte de los datos", widget=DateInput())
    scope = forms.ChoiceField(
        label="Alcance",
        choices=PeriodicReportSnapshot.Scope.choices,
    )
    subject_actor = forms.ModelChoiceField(
        label="Persona responsable",
        queryset=Actor.objects.none(),
        required=False,
    )

    def __init__(self, *args, user, cycle=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        standard_types = (
            ReportingPeriod.PeriodType.MONTHLY,
            ReportingPeriod.PeriodType.QUARTERLY,
            ReportingPeriod.PeriodType.SEMIANNUAL,
            ReportingPeriod.PeriodType.ANNUAL,
        )
        periods = ReportingPeriod.objects.filter(period_type__in=standard_types).select_related(
            "cycle"
        )
        if cycle is not None:
            periods = periods.filter(cycle=cycle)
        self.fields["period"].queryset = periods

        actors = Actor.objects.filter(is_active=True, kind=Actor.Kind.PERSON)
        if cycle is not None:
            actors = actors.filter(activity_executions__period__cycle=cycle).distinct()
        self.fields["subject_actor"].queryset = actors

        if not can_manage_planning(user):
            actor = user_actor(user)
            self.fields["scope"].initial = PeriodicReportSnapshot.Scope.PERSONAL
            self.fields["scope"].widget = forms.HiddenInput()
            self.fields["subject_actor"].queryset = Actor.objects.filter(
                pk=getattr(actor, "pk", None)
            )
            self.fields["subject_actor"].initial = actor
            self.fields["subject_actor"].widget = forms.HiddenInput()

    def clean(self):
        cleaned = super().clean()
        period = cleaned.get("period")
        cutoff = cleaned.get("cutoff_date")
        scope = cleaned.get("scope")
        subject = cleaned.get("subject_actor")
        if period and cutoff:
            if cutoff < period.start_date:
                self.add_error("cutoff_date", "No puede anteceder al inicio del periodo.")
            if cutoff > period.cycle.end_date:
                self.add_error("cutoff_date", "Debe pertenecer a la misma vigencia.")
        if scope == PeriodicReportSnapshot.Scope.PERSONAL and subject is None:
            self.add_error("subject_actor", "Seleccione la persona.")
        if scope == PeriodicReportSnapshot.Scope.ORGANIZATION:
            cleaned["subject_actor"] = None
        return cleaned
