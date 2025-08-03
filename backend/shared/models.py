from django.db import models
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower

# extend user of django
from django.contrib.auth.models import AbstractUser

# use unique identifiers for user id
import uuid

# Create your models here.
class User(AbstractUser): # new
    name = models.CharField(max_length=4, unique=True)
    email = models.EmailField(unique=True) # will check email format validity
    email_verified = models.BooleanField(default=False) # verification that user email is correct
    password = models.CharField(max_length=255)
    username = models.CharField(max_length=255, unique=True)
    profile_picture = models.ImageField(blank=True, null=True,upload_to='profile_pictures')
    restrict_access = models.BooleanField(default=False) # restrict user access for selected runsheet prefixes
    runsheet_access = models.PositiveIntegerField(default=0) # prefix ids to allow access to
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    otp_base32 =  models.CharField(max_length = 200, null = True)
    openid = models.UUIDField(default=uuid.uuid4,editable=False) # unique user ID for automatic login
    openid_2fa = models.BooleanField(default=False) # allow automatic login if 2FA is enabled

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name','username'] # username needed here to enable createsuperuser
    # do not forget to add to serializer if you add something here

    # uniqueness constraint on name and email individually and combined
    # do not forget to run makemigrations after making changes
    class Meta:
        constraints = [
            UniqueConstraint(
                Lower('name'),
                Lower('email'),
                name='unique_lower_name_email',
            ),
    ]

class Globals(models.Model):
    locale = models.PositiveSmallIntegerField(default=0)
    globe_area = models.PositiveSmallIntegerField(default=6)
    timezone = models.PositiveSmallIntegerField(default=0)
    fileserver_path = models.CharField(blank=True, max_length=255, default='')
    enforce_2fa = models.BooleanField(default=True)
    ical_password = models.CharField(blank=True, max_length=255, default='')

class Message(models.Model):
    date = models.DateTimeField(auto_now_add=True)
    from_user = models.CharField(max_length=4)
    to_user_id =  models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.CharField(max_length=255)
    new_message = models.BooleanField(default=False)

class BackupInternal(models.Model): # always stays on server
    users = models.FileField(blank=True, null=True,upload_to='backups')
    last_update = models.DateTimeField(auto_now=True)

class BackupExternal(models.Model): # can be imported/exported; file protected by encryption
    backup = models.FileField(blank=True, null=True,upload_to='backups')
    last_update = models.DateTimeField(auto_now=True)

class BackupEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    message = models.TextField(blank=True,max_length=1024)