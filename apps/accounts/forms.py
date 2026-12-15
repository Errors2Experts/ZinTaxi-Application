from django import forms
from django.contrib.auth import authenticate, get_user_model

User = get_user_model()


class StyledFormMixin:
    """Adds the CSS classes used by the portal theme to every widget."""

    def _style(self):
        for name, field in self.fields.items():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "check")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "input select")
            elif isinstance(w, forms.FileInput):
                w.attrs.setdefault("class", "input file")
            else:
                w.attrs.setdefault("class", "input")


class StyledForm(StyledFormMixin, forms.Form):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class StyledModelForm(StyledFormMixin, forms.ModelForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class LoginForm(StyledForm):
    username = forms.CharField(label="Mobile number, username or e-mail", widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, request=None, *a, **kw):
        self.request = request
        self.user = None
        super().__init__(*a, **kw)

    def clean(self):
        data = super().clean()
        if data.get("username") and data.get("password"):
            self.user = authenticate(self.request, username=data["username"], password=data["password"])
            if self.user is None:
                raise forms.ValidationError("Wrong login details. Please check and try again.")
        return data


class CustomerRegisterForm(StyledModelForm):
    first_name = forms.CharField(label="Full name", max_length=60)
    phone = forms.RegexField(r"^[0-9+\- ]{8,15}$", label="Mobile number", error_messages={"invalid": "Enter a valid mobile number."})
    email = forms.EmailField(required=False)
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput, min_length=6)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ["first_name", "phone", "email"]

    def clean_phone(self):
        phone = self.cleaned_data["phone"].replace(" ", "")
        if User.objects.filter(username=phone).exists() or User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("This mobile number is already registered. Please log in.")
        return phone

    def clean(self):
        data = super().clean()
        if data.get("password1") != data.get("password2"):
            self.add_error("password2", "Passwords do not match.")
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["phone"]
        user.phone = self.cleaned_data["phone"]
        user.role = User.Role.CUSTOMER
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class ProfileForm(StyledModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "photo"]
