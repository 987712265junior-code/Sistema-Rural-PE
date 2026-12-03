# SistemaRural-PE

Sistema de software multiparadigma para la gestión del Puesto de Salud Chontapaccha, Cajamarca, Perú.

## Objetivo

Digitalizar los procesos administrativos y clínicos del establecimiento de salud, facilitando la gestión de información y reduciendo errores de registro.

## Funcionalidades

- Gestión de pacientes, médicos y turnos.
- Registro y programación de citas médicas.
- Historias clínicas y atenciones médicas.
- Inventario de medicamentos.
- Generación de recetas médicas.
- Descuento automático del stock.
- Agenda semanal.
- Autenticación, roles y permisos.
- Reportes PDF y Excel.
- Auditoría y control de sesiones.
- Copias de seguridad.
- Almacenamiento permanente mediante SQLite.

## Tecnologías utilizadas

- Python 3
- Tkinter
- SQLite
- Pytest
- Git y GitHub
- Visual Studio Code

## Paradigmas implementados

- Programación orientada a objetos.
- Programación funcional.
- Programación orientada a eventos.

## Patrones de diseño

- Singleton: administración del inventario.
- Factory: creación de objetos Medicamento.

## Calidad del código

- Encapsulamiento.
- Getters y setters.
- Herencia, composición y agregación.
- Principios SOLID: SRP y LSP.
- Funciones map(), filter() y reduce().
- Validación de datos.
- Manejo de excepciones.
- Pruebas automatizadas.

## Seguridad

- Protección del DNI mediante HMAC-SHA256.
- Enmascaramiento del DNI.
- Autenticación de usuarios.
- Roles y permisos.
- Auditoría de operaciones.

El sistema es un prototipo académico que utiliza datos ficticios y requiere mejoras de seguridad antes de su implementación clínica real.

## Ejecución del sistema

```bash
python SistemaRural_PE_nuevo_diseno.py
```

## Pruebas automatizadas

Último resultado documentado de las pruebas de inventario y recetas:

- Pruebas ejecutadas: 7.
- Pruebas aprobadas: 7.
- Porcentaje de aprobación: 100 %.
- Tiempo de ejecución: 0.13 segundos.

## Integrantes - Grupo 6

- Aguilar Huertas, Anghie Abigail.
- Cotrina Walter, Rafael Alonso.
- Cueva Morales, Junior Ronaldinio.
- Floríndez Domínguez, Jhoselyn Thalia.
- Herrera Vásquez, Iyumy María Inés.

## Información académica

- Universidad Privada del Norte (UPN).
- Ingeniería de Sistemas Computacionales.
- Curso: Lenguajes de Programación.
- Código: UAIN1288P.
- Docente: Jhanz Ronald Pereda Cabanillas.
- Periodo: 2026-2.
