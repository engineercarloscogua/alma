from django import forms

from apps.governance.models import GovernanceReference
from apps.organization.models import Actor
from apps.responsibilities.models import ResponsibilityActivity

from .models import AnnualActivityPlan, ManagementCycle, ProgressReport, ReportingPeriod


class DateInput(forms.DateInput):
    input_type = "date"


class ManagementCycleForm(forms.ModelForm):
    class Meta:
        model = ManagementCycle
        fields = ("year", "name", "start_date", "end_date")
        widgets = {"start_date": DateInput(), "end_date": DateInput()}


class ReportingPeriodForm(forms.ModelForm):
    class Meta:
        model = ReportingPeriod
        fields = (
            "cycle",
            "period_type",
            "sequence",
            "name",
            "start_date",
            "end_date",
            "due_date",
        )
        widgets = {
            "start_date": DateInput(),
            "end_date": DateInput(),
            "due_date": DateInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        draft_cycles = ManagementCycle.objects.filter(status=ManagementCycle.Status.DRAFT)
        if self.instance and self.instance.pk:
            self.fields["cycle"].queryset = ManagementCycle.objects.filter(
                pk=self.instance.cycle_id
            )
            self.fields["cycle"].disabled = True
        else:
            self.fields["cycle"].queryset = draft_cycles


class CloneCycleForm(forms.Form):
    target_year = forms.IntegerField(
        label="Nueva vigencia",
        min_value=2000,
        max_value=2100,
    )
    name = forms.CharField(label="Nombre del nuevo ciclo", max_length=160)


class AnnualPlanItemForm(forms.ModelForm):
    reason = forms.CharField(
        label="Motivo del ajuste",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Este motivo quedará en la trazabilidad del plan.",
    )

    class Meta:
        model = AnnualActivityPlan
        fields = (
            "responsible_actor",
            "execution_frequency",
            "monitoring_frequency",
            "planned_start_date",
            "planned_end_date",
            "target_date",
        )
        widgets = {
            "planned_start_date": DateInput(),
            "planned_end_date": DateInput(),
            "target_date": DateInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsible_actor"].queryset = Actor.objects.filter(
            is_active=True,
            kind=Actor.Kind.PERSON,
        )


class PlanActivityCreateForm(forms.Form):
    code = forms.CharField(label="Código", max_length=50)
    description = forms.CharField(
        label="Actividad o punto de control",
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    macroprocess = forms.ModelChoiceField(
        label="Macroproceso",
        queryset=GovernanceReference.objects.none(),
    )
    evidence_minimum = forms.CharField(
        label="Evidencia mínima",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    information_classification = forms.ChoiceField(
        label="Clasificación de información",
        choices=ResponsibilityActivity.InformationClassification.choices,
    )
    supervision_control = forms.CharField(
        label="Control de supervisión",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    responsible_actor = forms.ModelChoiceField(
        label="Responsable",
        queryset=Actor.objects.none(),
    )
    execution_frequency = forms.ChoiceField(
        label="Frecuencia de ejecución",
        choices=AnnualActivityPlan.ExecutionFrequency.choices,
    )
    monitoring_frequency = forms.ChoiceField(
        label="Frecuencia de seguimiento",
        choices=AnnualActivityPlan.MonitoringFrequency.choices,
    )
    planned_start_date = forms.DateField(
        label="Inicio planeado",
        required=False,
        widget=DateInput(),
    )
    planned_end_date = forms.DateField(
        label="Fin planeado",
        required=False,
        widget=DateInput(),
    )
    target_date = forms.DateField(
        label="Fecha objetivo",
        required=False,
        widget=DateInput(),
    )
    reason = forms.CharField(
        label="Motivo de incorporación",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["macroprocess"].queryset = GovernanceReference.objects.filter(
            kind=GovernanceReference.Kind.MACROPROCESS,
            is_active=True,
        )
        self.fields["responsible_actor"].queryset = Actor.objects.filter(
            is_active=True,
            kind=Actor.Kind.PERSON,
        )

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if ResponsibilityActivity.objects.filter(code=code).exists():
            raise forms.ValidationError("Ya existe una actividad con este código.")
        return code


class PlanInclusionForm(forms.Form):
    reason = forms.CharField(
        label="Motivo",
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class PlanReassignmentForm(forms.Form):
    responsible_actor = forms.ModelChoiceField(
        label="Nueva persona responsable",
        queryset=Actor.objects.none(),
    )
    effective_from = forms.DateField(
        label="Aplicar desde",
        required=False,
        widget=DateInput(),
        help_text="Obligatoria si el ciclo ya está activo.",
    )
    reason = forms.CharField(
        label="Motivo de la reasignación",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsible_actor"].queryset = Actor.objects.filter(
            is_active=True,
            kind=Actor.Kind.PERSON,
        )


class ProgressReportForm(forms.ModelForm):
    class Meta:
        model = ProgressReport
        fields = ("progress_percentage", "summary", "risks", "next_steps")
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 5}),
            "risks": forms.Textarea(attrs={"rows": 3}),
            "next_steps": forms.Textarea(attrs={"rows": 3}),
        }
