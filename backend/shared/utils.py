from django.contrib.auth.tokens import PasswordResetTokenGenerator
from six import text_type

class TokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return (text_type(user.is_active)+text_type(user.pk)+text_type(timestamp))

class EmailTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return (text_type(user.email_verified)+text_type(user.pk)+text_type(timestamp))

class PasswordTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return (text_type(user.email)+text_type(user.pk)+text_type(timestamp))

token_generator = TokenGenerator()
email_token_generator = EmailTokenGenerator()
password_token_generator = PasswordTokenGenerator()