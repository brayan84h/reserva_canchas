from datetime import date
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib import messages
from .repo import ReservaRepository


def _usuario_actual(request):
    return request.session.get("usuario")


def _es_super_admin(usuario):
    return bool(usuario and usuario.get("tipo") == "admin" and usuario.get("rol") == "Admin General")


def index_view(request):
    usuario = _usuario_actual(request)
    if not usuario:
        return render(request, "reservas/landing.html")
    if usuario["tipo"] == "admin":
        return redirect("admin_panel")
    return redirect("reservar_cancha")


def reservar_cancha_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "cliente":
        messages.warning(request, "Inicia sesión como cliente para ver canchas y reservar.")
        return redirect("login")

    canchas = ReservaRepository.listar_canchas_activas()
    return render(
        request,
        "reservas/index.html",
        {"canchas": canchas, "hoy": date.today().isoformat(), "usuario": usuario},
    )


def disponibilidad_api(request):
    usuario = _usuario_actual(request)
    if not usuario:
        return JsonResponse([], safe=False, status=401)

    id_cancha = request.GET.get("id_cancha")
    fecha = request.GET.get("fecha")
    if not id_cancha or not fecha:
        return JsonResponse([], safe=False)
    horarios = ReservaRepository.obtener_horarios_disponibles(int(id_cancha), fecha)
    return JsonResponse(horarios, safe=False)


def crear_reserva_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "cliente":
        messages.warning(request, "Debes iniciar sesión como cliente para realizar una reserva.")
        return redirect("login")

    if request.method == "POST":
        id_cancha = int(request.POST.get("id_cancha"))
        id_horario = int(request.POST.get("id_horario"))
        fecha_reserva = request.POST.get("fecha_reserva")
        try:
            id_res = ReservaRepository.crear_reserva(usuario["id"], id_cancha, id_horario, fecha_reserva)
            messages.success(request, f"¡Reserva #{id_res} creada con éxito en estado 'pendiente'!")
            return redirect("mis_reservas")
        except Exception as e:
            messages.error(request, f"No se pudo completar la reserva: {e}")
    return redirect("reservar_cancha")


def mis_reservas_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "cliente":
        messages.warning(request, "Inicia sesión como cliente para ver tus reservas.")
        return redirect("login")

    reservas = ReservaRepository.listar_reservas_cliente(usuario["id"])
    _, metodos = ReservaRepository.listar_catalogos_admin()
    return render(
        request,
        "reservas/mis_reservas.html",
        {"reservas": reservas, "metodos": metodos, "usuario": usuario},
    )


def cancelar_reserva_cliente_view(request, id_reserva):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "cliente":
        messages.warning(request, "Inicia sesión como cliente.")
        return redirect("login")

    if request.method == "POST":
        motivo = request.POST.get("motivo", "")
        try:
            ReservaRepository.cancelar_reserva_cliente(id_reserva, usuario["id"], motivo)
            messages.success(
                request,
                f"Reserva #{id_reserva} cancelada correctamente. El horario ha quedado libre nuevamente.",
            )
        except Exception as e:
            messages.error(request, f"No se pudo cancelar la reserva: {e}")
    return redirect("mis_reservas")


def pagar_reserva_cliente_view(request, id_reserva):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "cliente":
        messages.warning(request, "Inicia sesión como cliente.")
        return redirect("login")

    if request.method == "POST":
        try:
            ReservaRepository.registrar_pago_cliente(
                id_reserva=id_reserva,
                id_cliente=usuario["id"],
                id_metodo_pago=int(request.POST.get("id_metodo_pago")),
                monto=request.POST.get("monto"),
                numero_autorizacion=request.POST.get("numero_autorizacion", ""),
                banco_emisor=request.POST.get("banco_emisor", ""),
                ultimos4=request.POST.get("ultimos4", ""),
                titular_tarjeta=request.POST.get("titular_tarjeta", ""),
            )
            messages.success(request, f"Pago en línea registrado con éxito para la reserva #{id_reserva}.")
        except Exception as e:
            messages.error(request, f"No se pudo procesar el pago: {e}")
    return redirect("mis_reservas")


# ==================== VISTAS SECCIONADAS DE ADMINISTRACIÓN ====================
def admin_panel_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        messages.error(request, "Acceso denegado. Área exclusiva de administradores.")
        return redirect("login")

    es_super = _es_super_admin(usuario)
    id_sucursal = None if es_super else usuario.get("id_sucursal")

    reservas = ReservaRepository.listar_reservas_admin(id_sucursal)
    estados, metodos = ReservaRepository.listar_catalogos_admin()
    clientes = ReservaRepository.listar_clientes()
    canchas = (
        ReservaRepository.listar_canchas_activas()
        if es_super
        else ReservaRepository.listar_canchas_por_sucursal(id_sucursal)
    )

    return render(
        request,
        "reservas/admin_panel.html",
        {
            "reservas": reservas,
            "estados": estados,
            "metodos": metodos,
            "clientes": clientes,
            "canchas": canchas,
            "hoy": date.today().isoformat(),
            "es_super_admin": es_super,
            "seccion_activa": "reservas",
            "usuario": usuario,
        },
    )


def admin_empresas_view(request):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede gestionar empresas y sucursales.")
        return redirect("admin_panel")

    empresas = ReservaRepository.listar_empresas()
    sucursales, _ = ReservaRepository.listar_sucursales_y_tipos()
    return render(
        request,
        "reservas/admin_empresas.html",
        {
            "empresas": empresas,
            "sucursales": sucursales,
            "es_super_admin": True,
            "seccion_activa": "empresas",
            "usuario": usuario,
        },
    )


def admin_canchas_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        messages.error(request, "Acceso denegado.")
        return redirect("login")

    es_super = _es_super_admin(usuario)
    id_sucursal = None if es_super else usuario.get("id_sucursal")
    sucursales, tipos_cancha = ReservaRepository.listar_sucursales_y_tipos()
    canchas = (
        ReservaRepository.listar_todas_las_canchas()
        if es_super
        else ReservaRepository.listar_canchas_por_sucursal(id_sucursal)
    )

    return render(
        request,
        "reservas/admin_canchas.html",
        {
            "canchas": canchas,
            "sucursales": sucursales,
            "tipos_cancha": tipos_cancha,
            "es_super_admin": es_super,
            "seccion_activa": "canchas",
            "usuario": usuario,
        },
    )


def admin_clientes_view(request):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede gestionar y eliminar clientes.")
        return redirect("admin_panel")

    clientes = ReservaRepository.listar_clientes()
    return render(
        request,
        "reservas/admin_clientes.html",
        {
            "clientes": clientes,
            "es_super_admin": True,
            "seccion_activa": "clientes",
            "usuario": usuario,
        },
    )


def crear_reserva_admin_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        messages.error(request, "Acceso denegado.")
        return redirect("login")

    if request.method == "POST":
        tipo_cliente = request.POST.get("tipo_cliente", "existente")
        id_cancha = int(request.POST.get("id_cancha"))
        id_horario = int(request.POST.get("id_horario"))
        fecha_reserva = request.POST.get("fecha_reserva")

        try:
            if tipo_cliente == "existente":
                id_cliente_existente = request.POST.get("id_cliente")
                id_res = ReservaRepository.crear_reserva_admin(
                    id_admin=usuario["id"],
                    id_cancha=id_cancha,
                    id_horario=id_horario,
                    fecha_reserva=fecha_reserva,
                    id_cliente_existente=id_cliente_existente,
                )
            else:
                nuevo_cliente = {
                    "primer_nombre": request.POST.get("primer_nombre", ""),
                    "segundo_nombre": request.POST.get("segundo_nombre", ""),
                    "primer_apellido": request.POST.get("primer_apellido", ""),
                    "segundo_apellido": request.POST.get("segundo_apellido", ""),
                    "telefono": request.POST.get("telefono", ""),
                    "correo": request.POST.get("correo", ""),
                    "password": request.POST.get("password", "123456"),
                }
                id_res = ReservaRepository.crear_reserva_admin(
                    id_admin=usuario["id"],
                    id_cancha=id_cancha,
                    id_horario=id_horario,
                    fecha_reserva=fecha_reserva,
                    nuevo_cliente=nuevo_cliente,
                )
            messages.success(request, f"Reserva #{id_res} creada y confirmada exitosamente.")
        except Exception as e:
            messages.error(request, f"No se pudo crear la reserva: {e}")

    return redirect("admin_panel")


def eliminar_reserva_admin_view(request, id_reserva):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede eliminar reservas.")
        return redirect("admin_panel")

    if request.method == "POST":
        try:
            ReservaRepository.eliminar_reserva(id_reserva)
            messages.success(request, f"Reserva #{id_reserva} eliminada permanentemente.")
        except Exception as e:
            messages.error(request, f"No se pudo eliminar la reserva: {e}")
    return redirect("admin_panel")


def crear_empresa_view(request):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede registrar empresas.")
        return redirect("admin_panel")

    if request.method == "POST":
        try:
            ReservaRepository.crear_empresa(
                nombre_fiscal=request.POST.get("nombre_fiscal", ""),
                rtn_nit=request.POST.get("rtn_nit", ""),
                correo_contacto=request.POST.get("correo_contacto", ""),
            )
            messages.success(request, "Empresa registrada correctamente.")
        except Exception as e:
            messages.error(request, f"Error al crear empresa: {e}")
    return redirect("admin_empresas")


def eliminar_empresa_view(request, id_empresa):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede eliminar empresas.")
        return redirect("admin_panel")

    if request.method == "POST":
        try:
            ReservaRepository.eliminar_empresa(id_empresa)
            messages.success(request, "Empresa eliminada correctamente.")
        except Exception as e:
            messages.error(request, f"No se pudo eliminar la empresa: {e}")
    return redirect("admin_empresas")


def crear_sucursal_view(request):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede crear nuevas sucursales.")
        return redirect("admin_panel")

    if request.method == "POST":
        try:
            ReservaRepository.crear_sucursal(
                id_empresa=int(request.POST.get("id_empresa")),
                nombre_sucursal=request.POST.get("nombre_sucursal", ""),
                direccion=request.POST.get("direccion", ""),
                telefono=request.POST.get("telefono", ""),
            )
            messages.success(request, "Sucursal creada correctamente con bloques horarios iniciales.")
        except Exception as e:
            messages.error(request, f"Error al crear sucursal: {e}")
    return redirect("admin_empresas")


def crear_cancha_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        messages.error(request, "Acceso denegado.")
        return redirect("login")

    if request.method == "POST":
        try:
            es_super = _es_super_admin(usuario)
            id_sucursal = (
                int(request.POST.get("id_sucursal"))
                if es_super
                else int(usuario["id_sucursal"])
            )
            ReservaRepository.crear_cancha(
                id_sucursal=id_sucursal,
                id_tipo_cancha=int(request.POST.get("id_tipo_cancha")),
                nombre=request.POST.get("nombre", ""),
                ubicacion_interna=request.POST.get("ubicacion_interna", ""),
                precio_hora=request.POST.get("precio_hora"),
            )
            messages.success(request, "Cancha agregada correctamente.")
        except Exception as e:
            messages.error(request, f"Error al agregar cancha: {e}")
    return redirect("admin_canchas")


def eliminar_cliente_view(request, id_cliente):
    usuario = _usuario_actual(request)
    if not _es_super_admin(usuario):
        messages.error(request, "Solo el Super Admin puede eliminar clientes.")
        return redirect("admin_panel")

    if request.method == "POST":
        try:
            ReservaRepository.eliminar_cliente(id_cliente)
            messages.success(request, "Cliente eliminado correctamente.")
        except Exception as e:
            messages.error(request, f"No se pudo eliminar el cliente: {e}")
    return redirect("admin_clientes")


def cambiar_estado_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        return redirect("login")

    if request.method == "POST":
        id_reserva = int(request.POST.get("id_reserva"))
        id_estado_nuevo = int(request.POST.get("id_estado_nuevo"))
        motivo = request.POST.get("motivo", "").strip()
        try:
            ReservaRepository.cambiar_estado_reserva(id_reserva, usuario["id"], id_estado_nuevo, motivo)
            messages.success(request, f"Estado de reserva #{id_reserva} actualizado y auditado.")
        except Exception as e:
            messages.error(request, f"Error al cambiar estado: {e}")
    return redirect("admin_panel")


def registrar_pago_view(request):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        return redirect("login")

    if request.method == "POST":
        id_reserva = int(request.POST.get("id_reserva"))
        id_metodo_pago = int(request.POST.get("id_metodo_pago"))
        monto = request.POST.get("monto")
        autorizacion = request.POST.get("numero_autorizacion", "")
        banco = request.POST.get("banco_emisor", "")
        try:
            ReservaRepository.registrar_pago(id_reserva, id_metodo_pago, monto, usuario["id"], autorizacion, banco)
            messages.success(request, f"Pago registrado correctamente en reserva #{id_reserva}.")
        except Exception as e:
            messages.error(request, f"Error al registrar pago: {e}")
    return redirect("admin_panel")


def auditoria_api(request, id_reserva):
    usuario = _usuario_actual(request)
    if not usuario or usuario["tipo"] != "admin":
        return JsonResponse([], safe=False, status=403)
    historial = ReservaRepository.obtener_historial_reserva(id_reserva)
    return JsonResponse(historial, safe=False)