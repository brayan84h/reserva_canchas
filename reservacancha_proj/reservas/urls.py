from django.urls import path
from . import views

urlpatterns = [
    path("", views.index_view, name="index"),
    path("reservar/", views.reservar_cancha_view, name="reservar_cancha"),
    path("api/disponibilidad/", views.disponibilidad_api, name="disponibilidad_api"),
    path("reservar/confirmar/", views.crear_reserva_view, name="crear_reserva"),
    path("mis-reservas/", views.mis_reservas_view, name="mis_reservas"),
    path("mis-reservas/<int:id_reserva>/cancelar/", views.cancelar_reserva_cliente_view, name="cancelar_reserva_cliente"),
    path("mis-reservas/<int:id_reserva>/pagar/", views.pagar_reserva_cliente_view, name="pagar_reserva_cliente"),
    path("panel-admin/", views.admin_panel_view, name="admin_panel"),
    path("panel-admin/empresas/", views.admin_empresas_view, name="admin_empresas"),
    path("panel-admin/canchas/", views.admin_canchas_view, name="admin_canchas"),
    path("panel-admin/clientes/", views.admin_clientes_view, name="admin_clientes"),
    path("panel-admin/reservas/crear/", views.crear_reserva_admin_view, name="crear_reserva_admin"),
    path("panel-admin/reservas/<int:id_reserva>/eliminar/", views.eliminar_reserva_admin_view, name="eliminar_reserva_admin"),
    path("panel-admin/empresas/crear/", views.crear_empresa_view, name="crear_empresa"),
    path("panel-admin/empresas/<int:id_empresa>/eliminar/", views.eliminar_empresa_view, name="eliminar_empresa"),
    path("panel-admin/sucursales/crear/", views.crear_sucursal_view, name="crear_sucursal"),
    path("panel-admin/canchas/crear/", views.crear_cancha_view, name="crear_cancha"),
    path("panel-admin/clientes/<int:id_cliente>/eliminar/", views.eliminar_cliente_view, name="eliminar_cliente"),
    path("panel-admin/estado/", views.cambiar_estado_view, name="cambiar_estado"),
    path("panel-admin/pago/", views.registrar_pago_view, name="registrar_pago"),
    path("api/auditoria/<int:id_reserva>/", views.auditoria_api, name="auditoria_api"),
]