"""WTForms used by the app: registration, login and complaint submission."""
from flask_wtf import FlaskForm
from wtforms import BooleanField, FileField, PasswordField, StringField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, ValidationError

from config import Config


class RegisterForm(FlaskForm):
    name = StringField("Full name", validators=[DataRequired(), Length(2, 100)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Phone (optional, for demo SMS)", validators=[Optional(), Length(max=20)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=6, max=100)])
    confirm = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")],
    )
    agree = BooleanField("I agree that my report data is stored for demo purposes",
                         validators=[DataRequired()])

    def validate_email(self, field):
        from app.models import User
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("This email is already registered. Please log in instead.")


class AuthorityRegisterForm(FlaskForm):
    """Official department staff sign-up - requires the department's
    invite code issued to the department."""
    name = StringField("Full name", validators=[DataRequired(), Length(2, 100)])
    email = StringField("Official email", validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Phone (optional)", validators=[Optional(), Length(max=20)])
    department = __import__("wtforms").SelectField(
        "Department", coerce=int, validators=[DataRequired(message="Select your department.")])
    invite_code = StringField("Official invite code",
                              validators=[DataRequired(message="Enter the invite code for your department."),
                                          Length(4, 20)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=6, max=100)])
    confirm = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")],
    )

    def validate_email(self, field):
        from app.models import User
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("This email is already registered. Please log in instead.")



class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])


class ComplaintForm(FlaskForm):
    description = TextAreaField(
        "What is the problem?",
        validators=[DataRequired(message="Please describe the problem."),
                    Length(min=10, max=1000,
                           message="Description must be between 10 and 1000 characters.")],
    )
    photo = FileField("Photo (optional but recommended)")

    def validate_photo(self, field):
        """Only allow safe image extensions (content is re-checked on save)."""
        if field.data and field.data.filename:
            name = field.data.filename.rsplit(".", 1)[-1].lower()
            if name not in Config.ALLOWED_IMAGE_EXTENSIONS:
                raise ValidationError(
                    f"Only {', '.join(sorted(Config.ALLOWED_IMAGE_EXTENSIONS))} images are allowed.")
