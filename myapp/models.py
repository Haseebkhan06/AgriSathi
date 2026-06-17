from django.db import models
from django.utils import timezone
from datetime import timedelta


# Create your models here.
class OTPCode(models.Model):
	"""One-time passcode for email/phone-based login verification.

	For demo purposes we store simple 6-digit numeric codes with expiry.
	Run `manage.py makemigrations` and `manage.py migrate` after adding this model.
	"""
	contact = models.CharField(max_length=254, help_text="Email address or phone number")
	code = models.CharField(max_length=6)
	created_at = models.DateTimeField(auto_now_add=True)
	expiry = models.DateTimeField()
	is_used = models.BooleanField(default=False)

	def mark_used(self):
		self.is_used = True
		self.save(update_fields=("is_used",))

	@classmethod
	def create_code(cls, contact, minutes_valid=10):
		from random import randint

		code = f"{randint(0, 999999):06d}"
		now = timezone.now()
		expiry = now + timedelta(minutes=minutes_valid)
		return cls.objects.create(contact=contact, code=code, expiry=expiry)

	def is_expired(self):
		return timezone.now() > self.expiry

	def __str__(self):
		return f"OTP for {self.contact} ({'used' if self.is_used else 'active'})"
