import re

from django import forms

from .validators import phone_validator


class PhoneField(forms.CharField):
    """Accepts '98765 43210' or '+91-98765-43210' and stores digits only."""

    default_validators = [phone_validator]

    def widget_attrs(self, widget):
        attrs = super().widget_attrs(widget)
        attrs.update({"pattern": r"\+?[0-9 \-]{7,20}", "title": "7-15 digits, optional leading +", "inputmode": "tel"})
        return attrs

    def to_python(self, value):
        value = super().to_python(value)
        return re.sub(r"[\s\-().]", "", value) if value else value


class BootstrapFormMixin:
    """Adds Bootstrap 5 CSS classes to every widget. Safe to call more than once."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_bootstrap()

    def apply_bootstrap(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)):
                continue  # Django puts widget.attrs on the wrapper <div>; styled via CSS instead
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            classes = widget.attrs.get("class", "").split()
            if css not in classes:
                classes.append(css)
            widget.attrs["class"] = " ".join(classes)
