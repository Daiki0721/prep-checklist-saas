import logging
import uuid
from django.contrib.auth import get_user_model
from django.conf import settings
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

logger = logging.getLogger(__name__)
# Djangoのカスタムユーザーモデルを取得
User = get_user_model()

#メールアドレスから、重複しないユニークなユーザー名を生成する関数
def _generate_unique_username(email: str) -> str:
    #@ より前の部分を小文字で取得。空なら "chef" を使う
    base = (email.split("@")[0] or "chef").lower()
    #英数字・_・. 以外の文字を _ に置換し、最大20文字に切り詰める
    sanitized = "".join(ch if ch.isalnum() or ch in {"_", "."} else "_" for ch in base)[:20]
    if not sanitized:
        sanitized = "chef"
    candidate = sanitized
    #その名前が既にDBにある間、繰り返す。
    while User.objects.filter(username=candidate).exists():
        #重複していたら、ランダム6文字を付ける
        candidate = f"{sanitized}_{uuid.uuid4().hex[:6]}"
    return candidate


class GoogleLoginView(APIView):
    """Google IDトークンを検証し、Djangoユーザー作成/取得後にJWTを返す"""
    
    #認証不要にする（ログイン前に呼ぶAPIなので）
    authentication_classes = []
    permission_classes = []
    

    def post(self, request):
        #フロントから送られた GoogleのIDトークン を取得し、前後の空白を除去。 Google IDトークン=credential
        credential = (request.data.get("credential") or "").strip()
        if not credential:
            return Response(
                {"detail": "Google credential (ID token) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not settings.GOOGLE_CLIENT_ID:
            return Response(
                {"detail": "GOOGLE_CLIENT_ID is not configured on the server."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            #Google が発行した ID トークン（JWT）の正当性を検証するための関数
            #引数; credential=Google IDトークン, request=HTTPリクエスト, audience=Google OAuth2 クライアントID
            id_info = id_token.verify_oauth2_token(
                credential,
                google_requests.Request(),
                audience=settings.GOOGLE_CLIENT_ID,
            )
        except ValueError as exc:
            logger.warning("Invalid Google ID token: %s", exc)
            return Response(
                {"detail": "Invalid or expired Google ID token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        email = (id_info.get("email") or "").strip().lower()
        email_verified = bool(id_info.get("email_verified", False))
        if not email or not email_verified:
            return Response(
                {"detail": "Verified Google email is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        given_name = (id_info.get("given_name") or "")[:150]
        family_name = (id_info.get("family_name") or "")[:150]

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.create_user(
                username=_generate_unique_username(email),
                email=email,
                first_name=given_name,
                last_name=family_name,
            )
            # パスワードログインを使わないソーシャルユーザーは unusable_password にする
            user.set_unusable_password()
            user.save()
        else:
            updated_fields = []
            if given_name and not user.first_name:
                user.first_name = given_name
                updated_fields.append("first_name")
            if family_name and not user.last_name:
                user.last_name = family_name
                updated_fields.append("last_name")
            if updated_fields:
                user.save(update_fields=updated_fields)

        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                },
            },
            status=status.HTTP_200_OK,
        )


class CurrentUserView(APIView):
    """現在のログインユーザー情報を返す（JWT認証確認用）"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
            }
        )
