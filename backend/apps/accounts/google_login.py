"""Google Identity Services popup exchange. Only FlairCharmz JWTs leave this endpoint."""
from datetime import timedelta
from hashlib import sha256
import secrets
import time
import requests

from django.conf import settings
from django.core import signing
from django.core.cache.backends.locmem import LocMemCache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from rest_framework.permissions import AllowAny
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.orders.views import get_cart
from .models import GoogleIdentity, UsedGoogleNonce, User
from .serializers import UserSerializer

SALT = 'accounts.google-login'
LIFETIME = 600
FAILED = "We couldn't sign you in. Please try again."
LINK = 'You already have an account with this email. Sign in to securely connect your Google account.'


class GoogleThrottle(SimpleRateThrottle):
    cache = LocMemCache('google-login-throttle', {})
    rate = '30/min'
    scope = 'google'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class GoogleView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [GoogleThrottle]
    parser_classes = [JSONParser]

    def post(self, request):
        origin = request.headers.get('Origin')
        if (not origin or origin not in settings.CORS_ALLOWED_ORIGINS
                or request.headers.get('X-FlairCharmz-Auth') != 'google'
                or request.content_type.split(';')[0] != 'application/json'):
            return Response({'error': FAILED}, status=403)
        if not settings.GOOGLE_CLIENT_ID:
            return Response({'error': 'Google sign-in is temporarily unavailable.'}, status=503)
        return self.exchange(request)


class GoogleChallenge(GoogleView):
    def exchange(self, request):
        nonce = signing.dumps([secrets.token_urlsafe(32), request.headers['Origin']], salt=SALT)
        return Response({'nonce': nonce})


def verify(credential, origin):
    if not isinstance(credential, str) or not 1 <= len(credential) <= 8192:
        raise ValueError()
    with requests.Session() as session:
        transport = Request(session=session)
        claims = id_token.verify_oauth2_token(
            credential, lambda *args, **kwargs: transport(*args, **dict(kwargs, timeout=5)),
            audience=settings.GOOGLE_CLIENT_ID,
        )
    subject, email, nonce = (claims.get(key) for key in ('sub', 'email', 'nonce'))
    if (claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com')
            or claims.get('aud') != settings.GOOGLE_CLIENT_ID
            or type(claims.get('exp')) is not int or claims['exp'] <= time.time()
            or claims.get('email_verified') is not True
            or not isinstance(subject, str) or not subject.strip() or len(subject) > 255
            or not isinstance(email, str) or len(email) > 254
            or not isinstance(nonce, str) or len(nonce) > 512):
        raise ValueError()
    validate_email(email)
    challenge = signing.loads(nonce, salt=SALT, max_age=LIFETIME)
    if not isinstance(challenge, list) or len(challenge) != 2 or challenge[1] != origin:
        raise ValueError()
    return claims


def customer(claims, password):
    subject = claims['sub']
    existing = GoogleIdentity.objects.filter(subject=subject).first()
    if existing:
        return User.objects.select_for_update().get(pk=existing.user_id)
    email = claims['email'].lower()
    matches = list(User.objects.select_for_update().filter(email__iexact=email)[:2])
    if len(matches) > 1:
        raise ValueError()
    if matches:
        user = matches[0]
        if not user.is_active or user.is_staff or user.is_superuser or hasattr(user, 'google_identity'):
            raise ValueError()
        if not password:
            return None
        if not isinstance(password, str) or len(password) > 4096 or not user.check_password(password):
            raise ValueError()
    else:
        if password:
            raise ValueError()
        user = User.objects.create_user(
            email=email, first_name=str(claims.get('given_name') or '')[:150],
            last_name=str(claims.get('family_name') or '')[:150],
        )
    GoogleIdentity.objects.create(user=user, subject=subject)
    return user


class GoogleLogin(GoogleView):
    def exchange(self, request):
        if not isinstance(request.data, dict):
            return Response({'error': FAILED}, status=400)
        try:
            claims = verify(request.data.get('credential'), request.headers['Origin'])
            digest = sha256(claims['nonce'].encode()).hexdigest()
            # A rejected linking attempt must also consume the challenge.
            with transaction.atomic():
                UsedGoogleNonce.objects.filter(created_at__lt=timezone.now() - timedelta(minutes=15)).delete()
                UsedGoogleNonce.objects.create(digest=digest)
            with transaction.atomic():
                user = customer(claims, request.data.get('password'))
                if user is None:
                    return Response({'error': LINK, 'link_required': True}, status=409)
                if not user.is_active or user.is_staff or user.is_superuser:
                    raise ValueError()
                get_cart(request, user)
                refresh = RefreshToken.for_user(user)
                user.last_login = timezone.now()
                user.save(update_fields=['last_login'])
                return Response({'user': UserSerializer(user).data, 'refresh': str(refresh),
                                 'access': str(refresh.access_token)})
        except (exceptions.TransportError, requests.RequestException):
            return Response({'error': "We're having a little trouble connecting. Please try again shortly."}, status=503)
        except (ValueError, TypeError, ValidationError, signing.BadSignature, IntegrityError,
                User.DoesNotExist, exceptions.GoogleAuthError):
            return Response({'error': FAILED}, status=400)
