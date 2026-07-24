from django import forms


class EvidenceForm(forms.Form):
    title = forms.CharField(label="Título", max_length=180)
    description = forms.CharField(
        label="Descripción", required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    file = forms.FileField(label="Archivo", required=False)
    external_url = forms.URLField(label="Enlace externo", required=False)
    notes = forms.CharField(
        label="Observaciones", required=False, widget=forms.Textarea(attrs={"rows": 2})
    )

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get("file")) == bool(cleaned.get("external_url")):
            raise forms.ValidationError("Adjunte un archivo o indique un enlace.")
        return cleaned


class EvidenceVersionForm(forms.Form):
    file = forms.FileField(label="Archivo", required=False)
    external_url = forms.URLField(label="Enlace externo", required=False)
    notes = forms.CharField(
        label="Observaciones", required=False, widget=forms.Textarea(attrs={"rows": 2})
    )

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get("file")) == bool(cleaned.get("external_url")):
            raise forms.ValidationError("Adjunte un archivo o indique un enlace.")
        return cleaned
