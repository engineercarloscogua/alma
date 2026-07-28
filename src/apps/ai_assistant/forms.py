from django import forms

from .models import AssistantFeedback


class AssistantQuestionForm(forms.Form):
    question = forms.CharField(
        label="Pregunta",
        min_length=10,
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": (
                    "Ejemplo: ¿Qué evidencia soporta el cierre trimestral y qué fuente lo exige?"
                ),
                "autocomplete": "off",
            }
        ),
        help_text=(
            "No incluyas datos médicos, salarios, identificaciones ni "
            "información personal sensible."
        ),
    )

    def clean_question(self):
        return " ".join(self.cleaned_data["question"].split())


class AssistantFeedbackForm(forms.ModelForm):
    class Meta:
        model = AssistantFeedback
        fields = ("rating", "comment")
        widgets = {
            "comment": forms.Textarea(attrs={"rows": 2, "placeholder": "Comentario opcional"})
        }

    def clean_comment(self):
        return " ".join(self.cleaned_data["comment"].split())
