# ControlHVAC — CMMS de Climatización y Gestión de Activos HVAC

![Versión](https://img.shields.io/badge/versión-1.1.2-0EA5E9?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Plataformas](https://img.shields.io/badge/Linux%20%7C%20Windows-PySide6-10B981?style=for-the-badge)

![ControlHVAC Screenshot](./screenshot.png)

**ControlHVAC** es un Sistema de Gestión de Mantenimiento Computarizado (**CMMS**) de escritorio, diseñado específicamente para departamentos de ingeniería, contratos de mantenimiento e instalaciones de climatización (**HVAC / BMS / Electromecánica**). Permite administrar de forma centralizada clientes, instalaciones, activos térmicos, incidencias/averías, órdenes de trabajo preventivas y correctivas, inventario de pañol/herramientas, repuestos, biblioteca documental técnica y **sincronización multi-equipo vía ownCloud (WebDAV)**.

---

## 🆕 Novedades de la Versión `v1.1.2`

- **☁️ Sincronización Multi-Equipo con ownCloud (WebDAV)**:
  - Nueva pestaña **Sincronización** en **Configuración** para mantener una fuente común de datos entre tu **PC de escritorio** y tu **portátil** usando tu servidor ownCloud (compatible con **IP fija** y **certificados SSL autofirmados**).
  - Motor de **sincronización bidireccional de 3 vías** basado en manifiesto SHA-256 con análisis previo (*vista previa de cambios*), políticas configurables ante conflictos, respaldo preventivo local automático (`.zip`) antes de sobrescribir archivos, acceso rápido en la barra inferior y sincronización automática opcional al iniciar y al cerrar la aplicación.
- **❄️ Especificaciones Técnicas Ampliadas en Torres de Enfriamiento y Tratamiento de Agua**:
  - En **Torres de Enfriamiento**: nuevo campo personalizable **Tracción / Transmisión del Ventilador** (*Transmisión por Correa(s) y Poleas*, *Acoplamiento Directo al Eje*, *Motorreductor / Caja Reductora*, *Motorreductor con Eje Cardán*, *Motor EC Directo*) y campo dinámico **Cantidad de Correas**.
  - En **Tratamiento de Agua**: soporte incorporado para **Desincrustante por Ultrasonido** (en Tipo de Tratamiento, Sistema de Dosificación / Transductores y checklist de mantenimiento).
- **🪟 Instalador de Windows con Verificación de Python y `venv`**:
  - El instalador para Windows (`ControlHVAC_Setup_v1.1.2.exe`, `Instalar_ControlHVAC.bat` y `run.bat`) ahora verifica automáticamente Python 3.10+, Microsoft Visual C++ Runtime y las dependencias de Python, ofreciendo descargarlos e instalarlos automáticamente si faltan y dejando operativo el entorno virtual (`venv`).
- **🐍 Entorno Virtual Inteligente (`run.sh`)**:
  - Detección dinámica de versiones de Python (`3.10`, `3.12`, `3.13`, `3.14`, `3.15+`) con auto-reparación de enlaces y migración automática de paquetes cuando el sistema operativo actualiza su versión de Python.
- **📦 Paquetes Oficiales y Compilación Automatizada en GitHub Releases**:
  - Instalador y ejecutable portátil nativos para **Windows** (`.exe`), paquete **Debian/Ubuntu** (`.deb`) y paquete universal **Flatpak** (`.flatpak`) generados automáticamente en la sección de [Releases](https://github.com/victorse09/controlhvac/releases).

---

## ✨ Características Principales

- **📊 Panel de Control (Dashboard) en Tiempo Real**:
  - KPIs ejecutivos del estado operativo del parque de equipos, estado de integración BMS/Control, alertas de stock crítico y resumen de órdenes e incidencias activas.
- **🏢 Gestión Jerárquica de Clientes, Sitios y Áreas**:
  - Organización multinivel (*Cliente → Instalación/Edificio → Piso/Área → Equipo*) con filtros rápidos y buscador inteligente.
- **❄️ Catálogo Especializado de Equipos HVAC (18 Tipos de Sistemas)**:
  - Soporte nativo con iconografía vectorial dedicada y fichas técnicas parametrizadas con **selectores de unidades de medida** para:
    - **Manejadoras de Aire (`AHU / UMA`)**
    - **Fan Coils (`FCU`)** (incluyendo bomba de condensado y selectores de caudal/potencia)
    - **Cajas de Volumen Variable (`VAV`)**
    - **Equipos Split / Multi-Split** (presentaciones Muro, Cielo, Piso-Cielo, Ducto, Baja Silueta, Cassette, etc. + bomba de condensado)
    - **Compactos de Ducto Condensados por Agua (`WSHP`)**
    - **Equipos `Rooftop`** (capacidad en `Ton`, `BTU/h`, `HP`, `kW`)
    - **Enfriadores de Líquido (`Chillers` Aire/Agua)**
    - **Torres de Enfriamiento (`Cooling Towers`)** (intercambiador de láminas/film, tracción/transmisión del ventilador y cantidad de correas, llenado de piscina, drenaje y purga)
    - **Bombas Centrífugas e Hidrónicas (`Pumps`)**
    - **Estanques de Expansión (`Expansion Tanks`)**
    - **Sistemas de Tratamiento de Agua**
    - **Sistemas `VRV / VRF` (Unidades Exteriores, Unidades Interiores y Cajas `HR / BS` Heat Recovery)**
    - **Ventiladores de Extracción / Inyección / Presurización (`Fans`)**
    - **Gabinetes y Tableros Eléctricos (`Electrical Cabinets`)**
    - **Inversores / Variadores de Frecuencia (`VFD / VDF`)**
    - **Termos Eléctricos de Agua (`Electric Water Heaters`)** (monofásicos/trifásicos, ánodo de sacrificio, válvula de alivio/sobrepresión, resistencias)
- **⚠️ Gestión de Averías, Observaciones e Incidencias**:
  - Registro detallado de fallas con severidad, evidencias fotográficas, notas de seguimiento cronológicas, costos de reparación y exportación de reportes técnicos en **PDF** y **Excel/CSV**.
- **📋 Órdenes de Trabajo (`OTM` Preventivas y `OTS` Correctivas)**:
  - Checklists dinámicos por tipo de equipo, asignación de técnicos, consumo automático de repuestos e insumos y generación de guías de servicio en PDF.
- **🗓️ Tablero de Tareas y Planificación**:
  - Vista de programación y seguimiento de mantenimientos periódicos.
- **🧰 Pañol (Insumos, EPP y Herramientas) + 📦 Repuestos**:
  - Control de existencias, alertas de stock mínimo, movimientos de entrada/salida, préstamos y asignación de herramientas a técnicos.
- **📚 Librería Técnica Documental**:
  - Repositorio de manuales, planos, diagramas eléctricos y hojas de datos con apertura directa del archivo o su carpeta contenedora.
- **☁️ Sincronización ownCloud & 🛡️ Respaldos con Manifiesto**:
  - Sincronización multi-equipo vía WebDAV y copias de seguridad comprimidas (`.zip`) con verificación de integridad SHA-256 y restauración selectiva o completa.
- **🎨 Interfaz Moderna y Sistema de Temas**:
  - 7 temas visuales profesionales (oscuro y claro), tarjetas modernas, logotipo corporativo personalizable y listas desplegables 100% editables desde **Configuración**.

---

## 📦 Descarga de Instaladores y Paquetes (Releases)

Descarga la última versión lista para usar desde la sección **[GitHub Releases](https://github.com/victorse09/controlhvac/releases/latest)**:

| Plataforma | Archivo en Release | Uso / Instalación |
| :--- | :--- | :--- |
| **Windows (Instalador)** | `ControlHVAC_Setup_v1.1.2.exe` | Asistente gráfico de instalación con accesos directos y desinstalador |
| **Windows (Portátil)** | `ControlHVAC_v1.1.2_Windows_Portable.exe` | Ejecutable único sin instalación (hacer doble clic directamente) |
| **Linux (Debian / Ubuntu)** | `controlhvac_1.1.2_all.deb` | `sudo apt install ./controlhvac_1.1.2_all.deb` |
| **Linux (Universal Flatpak)** | `ControlHVAC-v1.1.2-x86_64.flatpak` | `flatpak install --user ControlHVAC-v1.1.2-x86_64.flatpak` |

### Cómo ejecutar después de instalar los paquetes Linux

- **Paquete `.deb`**: abre **ControlHVAC** desde el menú de aplicaciones o ejecuta `controlhvac` en la terminal.
- **Paquete Flatpak**: abre **ControlHVAC** desde el menú de aplicaciones o ejecuta:
  ```bash
  flatpak run com.hvacsystems.ControlHVAC
  ```

---

## 🛠️ Requisitos del Sistema (Ejecución desde Código Fuente)

- **Python**: `3.10` o superior (compatible con `3.10`, `3.12`, `3.13`, `3.14` y futuras versiones)
- **Sistema Operativo**: Linux, Windows 10/11 o macOS
- **Dependencias principales** (instaladas automáticamente en el entorno virtual):
  - `PySide6 >= 6.7.0` (`Qt6` para Python)
  - `Pillow >= 10.0.0`
  - `openpyxl >= 3.1.0`
  - `fpdf2 >= 2.7.0`

---

## 🚀 Instalación y Ejecución desde Código Fuente

### En Linux / macOS

El proyecto incluye el script automatizado [`run.sh`](./run.sh) que detecta dinámicamente tu versión de Python, crea o actualiza automáticamente el entorno virtual (`venv`), instala las dependencias e inicia la aplicación:

```bash
git clone https://github.com/victorse09/controlhvac.git
cd controlhvac
chmod +x run.sh
./run.sh
```

### En Windows

Puedes ejecutar directamente [`run.bat`](./run.bat) haciendo doble clic o desde la terminal:

```bat
git clone https://github.com/victorse09/controlhvac.git
cd controlhvac
run.bat
```

### Generación Local de Paquetes Linux

```bash
# Generar paquete .deb (requiere dpkg-deb)
./packaging/build_deb.sh

# Generar paquete Flatpak (requiere flatpak y flatpak-builder)
./packaging/build_flatpak.sh
```

---

## ☁️ Configuración de Sincronización con ownCloud

Para compartir la misma base de datos entre tu **PC de escritorio** y tu **portátil**:

1. Abre **Configuración → Sincronización**.
2. Ingresa la dirección IP fija o URL de tu servidor ownCloud (ej. `https://TU_IP/owncloud` o `http://TU_IP/owncloud`), la carpeta remota (ej. `ControlHVAC`), tu **usuario** y **contraseña**.
3. Si tu servidor con IP fija utiliza un certificado HTTPS autofirmado, marca **"Ignorar errores de certificado SSL"**.
4. Pulsa **Probar Conexión** y luego **Sincronizar Ahora (Bidireccional)**.
5. Repite los mismos pasos en tu segundo equipo y opcionalmente activa la sincronización automática al iniciar y al cerrar la aplicación.

---

## 📁 Estructura del Proyecto

```text
ControlHVAC/
├── .github/workflows/       # Pipeline CI/CD de compilación y publicación de Releases
├── assets/                  # Íconos SVG/PNG/ICO de navegación, estados y equipos HVAC
├── packaging/               # Scripts y manifiestos para .deb y Flatpak
│   ├── build_deb.sh
│   ├── build_flatpak.sh
│   └── flatpak/
├── src/
│   ├── app/                 # Configuración (v1.1.2) y gestión de estado local
│   ├── core/
│   │   ├── models/          # Modelos de dominio (Equipos, OT, Averías, Inventario, Librería)
│   │   └── services/        # Lógica de negocio, respaldos, PDFs/Excel y sincronización ownCloud
│   ├── data/                # Motor de persistencia JSON atómico con copias .bak
│   ├── ui/
│   │   ├── dialogs/         # Diálogos modernos (Equipos, OT, Averías, Pañol, Config, Sync)
│   │   ├── views/           # Vistas principales de cada módulo
│   │   └── widgets/         # Barra lateral y componentes reutilizables
│   └── main.py              # Punto de entrada de la aplicación
├── ControlHVAC.spec         # Especificación PyInstaller (carpeta para instalador Windows)
├── ControlHVAC_onefile.spec # Especificación PyInstaller (ejecutable portátil único Windows)
├── installer.iss            # Script de instalador Inno Setup para Windows
├── requirements.txt         # Dependencias de Python
├── run.sh                   # Lanzador automático con auto-reparación de venv (Linux/macOS)
└── run.bat                  # Lanzador automático para Windows
```

---

## 👤 Autor

- **Victor** (`victorse09@gmail.com`) — [github.com/victorse09](https://github.com/victorse09)
