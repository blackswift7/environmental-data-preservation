from django import forms


class RangeForm(forms.Form):
    """The part of a record to show. Empty fields mean the whole record."""

    date_from = forms.DateField(required=False, label="From")
    date_to = forms.DateField(required=False, label="To")

    def __init__(self, data, first, last):
        given = {name: data.get(name) for name in ("date_from", "date_to")}
        super().__init__(
            {
                "date_from": given["date_from"] or first.isoformat(),
                "date_to": given["date_to"] or last.isoformat(),
            }
        )
        self.first, self.last = first, last
        for field in self.fields.values():
            field.widget = forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date", "min": first, "max": last, "class": "form-control"},
            )

    def clean(self):
        values = super().clean()
        if self.errors:
            return values
        first = max(values["date_from"], self.first)
        last = min(values["date_to"], self.last)
        if first > last:
            raise forms.ValidationError(
                f"There is no data in this range. The record covers {self.first} to {self.last}, "
                "and the first day must not be after the last."
            )
        return {"date_from": first, "date_to": last}
