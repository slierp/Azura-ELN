from django.urls import path
from .views import RegisterView, AdminRegisterView, LoginView, AutoLoginView, LoginOTPView, LogoutView, ActivateView, EmailVerificationView, PasswordResetRequestView, PasswordResetView, ResendTokenView
from .views import AdminPasswordResetRequestView
from .tools import ProfileView, GetProfilesView, EditProfileView, DeleteProfileView, GetGlobalsView, EditGlobalsView, TestEmailView
from .tools import MessageView, TimeView, GetActiveProfilesView, EditProfilePictureView, DeleteProfilePictureView, GetProfilePictureView
from .services import CreateInternalBackupView, BackupStatusView, RestoreBackupView, CreateExternalBackupView, ExternalBackupView, GetBackupEventLog, ClearBackupEventLog

urlpatterns = [
    path('register', RegisterView.as_view()),
    path('admin-register', AdminRegisterView.as_view()),
    path('login', LoginView.as_view()),
    path('auto-login', AutoLoginView.as_view()),    
    path('login-otp', LoginOTPView.as_view()),
    path('user_profile', ProfileView.as_view()),
    path('logout', LogoutView.as_view()),
    path('activate/<uidb64>/<token>', ActivateView.as_view(), name="activate"),
    path('verify/<uidb64>/<token>', EmailVerificationView.as_view(), name="verify"),
    path('reset-request', PasswordResetRequestView.as_view()),
    path('admin-reset-request', AdminPasswordResetRequestView.as_view()),
    path('reset-password/<uidb64>/<token>', PasswordResetView.as_view()),
    path('get-profiles', GetProfilesView.as_view()),
    path('get-active-profiles', GetActiveProfilesView.as_view()),
    path('edit-profile', EditProfileView.as_view()),
    path('delete-profile', DeleteProfileView.as_view()),
    path('get-globals', GetGlobalsView.as_view()),
    path('edit-globals', EditGlobalsView.as_view()),
    path('test-email', TestEmailView.as_view()),
    path('send-message', MessageView.as_view()),
    path('get-messages', MessageView.as_view()),
    path('delete-message', MessageView.as_view()),
    path('get-time', TimeView.as_view()),
    path('edit-profile-picture', EditProfilePictureView.as_view()),
    path('delete-profile-picture', DeleteProfilePictureView.as_view()),
    path('files/profile_pictures/<str:path>', GetProfilePictureView.as_view()),
    path('resend-token', ResendTokenView.as_view()),

    path('get-profiles-backup-status', BackupStatusView.as_view()),
    path('create-profiles-internal-backup', CreateInternalBackupView.as_view()),
    path('create-profiles-external-backup', CreateExternalBackupView.as_view()),
    path('download-profiles-external-backup', ExternalBackupView.as_view()),
    path('upload-profiles-external-backup', ExternalBackupView.as_view()),
    path('restore-profiles-backup', RestoreBackupView.as_view()),
    path('get-profiles-backup-event-log-data', GetBackupEventLog.as_view()),
    path('clear-profiles-backup-event-log-data', ClearBackupEventLog.as_view()),
]