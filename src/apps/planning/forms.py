from django import forms

from .models import ManagementCycle, ProgressReport, ReportingPeriod


class DateInput(forms.DateInput):
    input_type = "date"


class ManagementCycleForm(forms.ModelForm):
    class Meta:
        model = ManagementCycle
        fields = ("year", "name", "start_date", "end_date", "status")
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
            "status",
        )
        widgets = {
            "start_date": DateInput(),
            "end_date": DateInput(),
            "due_date": DateInput(),
        }


class ProgressReportForm(forms.ModelForm):
    class Meta:
        model = ProgressReport
        fields = ("progress_percentage", "summary", "risks", "next_steps")
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 5}),
            "risks": forms.Textarea(attrs={"rows": 3}),
            "next_steps": forms.Textarea(attrs={"rows": 3}),
        }
