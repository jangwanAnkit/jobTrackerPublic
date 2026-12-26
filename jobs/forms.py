from django import forms
from .models import Job


class JobForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = [
            "title", "company", "location", "source", "source_url",
            "status", "salary_range", "notes", "priority", "applied_at", "tags",
        ]
        widgets = {
            "applied_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }
