from .permissions import is_platform_admin, is_th_head, user_actor


def alma_role_context(request):
    user = request.user
    if not user.is_authenticated:
        return {
            "alma_role_mode": "anonymous",
            "alma_role_label": "",
            "alma_actor": None,
            "alma_is_evaluator": False,
            "alma_is_evaluated": False,
        }

    actor = user_actor(user)
    if is_platform_admin(user):
        mode = "admin"
        label = "Administración de plataforma"
    elif is_th_head(user):
        mode = "evaluator"
        label = "Jefatura · Rol evaluador"
    else:
        mode = "evaluated"
        label = "Personal · Rol evaluado"

    return {
        "alma_role_mode": mode,
        "alma_role_label": label,
        "alma_actor": actor,
        "alma_is_evaluator": mode == "evaluator",
        "alma_is_evaluated": mode == "evaluated",
    }
