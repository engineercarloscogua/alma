from django import forms

from apps.planning.models import ReportingPeriod

from .models import IndicatorMeasurement


class MeasurementForm(forms.Form):
    period = forms.ModelChoiceField(
        label="Periodo",
        queryset=ReportingPeriod.objects.none(),
    )
    data_state = forms.ChoiceField(
        label="Estado del dato",
        choices=IndicatorMeasurement.DataState.choices,
    )
    numerator = forms.DecimalField(
        label="Numerador", required=False, max_digits=24, decimal_places=8
    )
    denominator = forms.DecimalField(
        label="Denominador", required=False, max_digits=24, decimal_places=8
    )
    observations = forms.CharField(
        label="Observaciones",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    applicability_reason = forms.CharField(
        label="Justificación de no aplica",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, indicator_version, **kwargs):
        super().__init__(*args, **kwargs)
        self.indicator_version = indicator_version
        self.fields["period"].queryset = ReportingPeriod.objects.filter(
            cycle__year=indicator_version.effective_year,
            status=ReportingPeriod.Status.OPEN,
        ).select_related("cycle")

    def clean(self):
        cleaned = super().clean()
        data_state = cleaned.get("data_state")
        numerator = cleaned.get("numerator")
        denominator = cleaned.get("denominator")
        if data_state == IndicatorMeasurement.DataState.DATA:
            if numerator is None:
                self.add_error("numerator", "Registre el numerador; cero es válido.")
            if denominator is None or denominator <= 0:
                self.add_error("denominator", "Debe ser mayor que cero.")
        else:
            if numerator is not None:
                self.add_error("numerator", "No registre valores para este estado.")
            if denominator is not None:
                self.add_error("denominator", "No registre valores para este estado.")
        if (
            data_state == IndicatorMeasurement.DataState.NOT_APPLICABLE
            and not cleaned.get("applicability_reason", "").strip()
        ):
            self.add_error("applicability_reason", "Explique por qué el indicador no aplica.")
        return cleaned


class IndicatorDecisionForm(forms.Form):
    comment = forms.CharField(
        label="Comentario",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
