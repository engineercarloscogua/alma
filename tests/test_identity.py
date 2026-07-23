import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError


@pytest.mark.django_db
def test_user_display_name_prefers_full_name():
    user = get_user_model().objects.create_user(
        username="jefe.th",
        email="jefe@example.test",
        first_name="Jefatura",
        last_name="Talento Humano",
    )

    assert user.display_name == "Jefatura Talento Humano"


@pytest.mark.django_db(transaction=True)
def test_user_email_is_unique():
    users = get_user_model()
    users.objects.create_user(username="usuario.1", email="persona@example.test")

    with pytest.raises(IntegrityError):
        users.objects.create_user(username="usuario.2", email="persona@example.test")
