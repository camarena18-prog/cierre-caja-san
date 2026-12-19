# ==========================================================================
#  Instalador - Cierre de Caja para Japain SAN
#
#  Uso normal: doble clic en INSTALAR.bat (lo descarga de GitHub y lo corre).
#  Manual:     powershell -ExecutionPolicy Bypass -File instalar.ps1 [opciones]
#
#  Opciones:
#    -Destino  C:\CierreCaja     carpeta del programa
#    -Origen   <carpeta>         usar archivos locales en vez de GitHub
#    -SinPython                  no instalar Python (solo buscarlo)
#    -SinConfigurar              no abrir el asistente de configuracion
#    -SinAccesoDirecto           no crear el acceso directo del escritorio
#
#  Que hace:
#    1. Busca Python 3.10+ de 32 bits (Japain lo requiere). Si no hay, lo instala
#       (solo para este usuario, sin pedir administrador).
#    2. Copia el programa a la carpeta destino. Si ya estaba instalado, NO toca
#       config.py ni la carpeta de cierres.
#    3. Si no hay config.py, abre el asistente de configuracion del negocio.
#    4. Crea el acceso directo en el escritorio.
#  (Archivo en ASCII a proposito: PowerShell 5.1 lee mal los acentos sin BOM.)
# ==========================================================================
param(
    [string]$Destino = 'C:\CierreCaja',
    [string]$Repo = 'camarena18-prog/cierre-caja-san',
    [string]$Rama = 'main',
    [string]$Origen = '',
    [string[]]$VersionesPython = @('3.14.11', '3.14.10', '3.13.17'),
    [switch]$SinPython,
    [switch]$SinConfigurar,
    [switch]$SinAccesoDirecto
)

$ErrorActionPreference = 'Stop'
$esWindows = ($env:OS -eq 'Windows_NT')
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest mucho mas rapido

function Paso($t)  { Write-Host ''; Write-Host "==> $t" -ForegroundColor Cyan }
function Ok($t)    { Write-Host "    [OK] $t" -ForegroundColor Green }
function Aviso($t) { Write-Host "    [!] $t" -ForegroundColor Yellow }

# Archivos que nunca se sobrescriben al reinstalar
$Protegidos = @('config.py', 'python32.txt')

# --------------------------------------------------------------------------
#  1. Python de 32 bits
# --------------------------------------------------------------------------
function Probar-Python([string]$exe, [string[]]$pre = @()) {
    # Devuelve la ruta real de python.exe si es 32 bits, >= 3.10 y con tkinter
    # (Continue: en PowerShell 5.1 un mensaje en stderr con 'Stop' aborta todo)
    $ErrorActionPreference = 'Continue'
    try {
        # Sin comillas dobles dentro: PowerShell 5.1 las borra al llamar programas
        $codigo = "import struct,sys,tkinter; print(struct.calcsize('P')*8, sys.version_info[0], sys.version_info[1], sys.executable)"
        $out = & $exe @pre -c $codigo 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        $p = ("$out").Trim().Split(' ', 4)
        if ($p[0] -eq '32' -and [int]$p[1] -eq 3 -and [int]$p[2] -ge 10) { return $p[3] }
    } catch {}
    return $null
}

function Buscar-Python32 {
    # a) lanzador py
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $r = Probar-Python 'py' @('-3-32')
        if ($r) { return $r }
    }
    # b) carpetas tipicas
    $patrones = @()
    if ($env:LOCALAPPDATA) { $patrones += "$env:LOCALAPPDATA\Programs\Python\Python3*-32\python.exe" }
    if (${env:ProgramFiles(x86)}) {
        $patrones += "${env:ProgramFiles(x86)}\Python3*\python.exe"
        $patrones += "${env:ProgramFiles(x86)}\Python\Python3*\python.exe"
    }
    $patrones += 'C:\Python3*-32\python.exe', 'C:\Python3*\python.exe'
    foreach ($pat in $patrones) {
        $candidatos = Get-ChildItem -Path $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
        foreach ($c in $candidatos) {
            $r = Probar-Python $c.FullName
            if ($r) { return $r }
        }
    }
    # c) python del PATH
    foreach ($n in @('python', 'python3')) {
        if (Get-Command $n -ErrorAction SilentlyContinue) {
            $r = Probar-Python $n
            if ($r) { return $r }
        }
    }
    return $null
}

function Instalar-Python32 {
    foreach ($v in $VersionesPython) {
        $url = "https://www.python.org/ftp/python/$v/python-$v.exe"   # sin -amd64 = 32 bits
        $tmp = Join-Path $env:TEMP "python-$v-32bits.exe"
        try {
            Write-Host "    Descargando Python $v (32 bits)..."
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp
        } catch {
            Aviso "No se pudo descargar $url"
            continue
        }
        Write-Host '    Instalando (puede tardar 1-2 minutos)...'
        $argumentos = '/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 Include_launcher=1 ' +
                'Include_tcltk=1 Include_pip=1 Include_test=0 Include_doc=0 PrependPath=0 Shortcuts=0'
        $proc = Start-Process -FilePath $tmp -ArgumentList $argumentos -Wait -PassThru
        Remove-Item $tmp -ErrorAction SilentlyContinue
        if ($proc.ExitCode -eq 0 -or $proc.ExitCode -eq 3010) { return $true }
        Aviso "El instalador de Python termino con codigo $($proc.ExitCode)"
    }
    return $false
}

function Ruta-Corta([string]$ruta) {
    # Ruta 8.3 sin acentos/espacios, para que cmd la lea bien desde python32.txt
    if (-not $esWindows) { return $ruta }
    try {
        $c = (New-Object -ComObject Scripting.FileSystemObject).GetFile($ruta).ShortPath
        if ($c -and $c -match '^[\x20-\x7E]+$') { return $c }
    } catch {}
    return $ruta
}

# --------------------------------------------------------------------------
#  2. Archivos del programa
# --------------------------------------------------------------------------
function Obtener-Origen {
    if ($Origen) {
        if (Test-Path (Join-Path $Origen 'programa\CIERRE_CAJA.py')) { return $Origen }
        if (Test-Path (Join-Path $Origen 'CIERRE_CAJA.py')) { return (Split-Path $Origen -Parent) }
        throw "No encuentro programa\CIERRE_CAJA.py en $Origen"
    }
    if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'programa\CIERRE_CAJA.py'))) {
        return $PSScriptRoot
    }
    $zip = Join-Path $env:TEMP 'cierre-caja-san.zip'
    $dir = Join-Path $env:TEMP ('cierre-caja-san_' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
    $url = "https://codeload.github.com/$Repo/zip/refs/heads/$Rama"
    Write-Host "    Descargando programa de GitHub ($Repo)..."
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
    Expand-Archive -Path $zip -DestinationPath $dir -Force
    Remove-Item $zip -ErrorAction SilentlyContinue
    $raiz = Get-ChildItem $dir -Directory | Select-Object -First 1
    if (-not $raiz -or -not (Test-Path (Join-Path $raiz.FullName 'programa\CIERRE_CAJA.py'))) {
        throw 'La descarga de GitHub no tiene la carpeta programa.'
    }
    return $raiz.FullName
}

function Copiar-Programa([string]$src, [string]$dst) {
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    $prog = Join-Path $src 'programa'
    $n = 0
    foreach ($f in (Get-ChildItem -Path $prog -Recurse -File)) {
        $rel = $f.FullName.Substring($prog.Length).TrimStart('\', '/')
        if ($Protegidos -contains $f.Name) { continue }
        if ($rel -match '__pycache__') { continue }
        $dest = Join-Path $dst $rel
        New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) | Out-Null
        Copy-Item -LiteralPath $f.FullName -Destination $dest -Force
        $n++
    }
    $ver = Join-Path $src 'VERSION'
    if (Test-Path $ver) { Copy-Item $ver (Join-Path $dst 'VERSION') -Force }
    return $n
}

function Crear-Acceso([string]$dst, [string]$nombre) {
    $escritorio = [Environment]::GetFolderPath('Desktop')
    $nombre = ($nombre -replace '[\\/:*?"<>|]', '').Trim()
    $lnk = Join-Path $escritorio "Cierre de Caja $nombre.lnk"
    $sh = New-Object -ComObject WScript.Shell
    $a = $sh.CreateShortcut($lnk)
    $a.TargetPath = Join-Path $dst 'ABRIR_CIERRE_CAJA.bat'
    $a.WorkingDirectory = $dst
    $a.Description = "Cierre de Caja - $nombre"
    $a.Save()
    return $lnk
}

# --------------------------------------------------------------------------
#  Principal
# --------------------------------------------------------------------------
Write-Host '=================================================='
Write-Host '   INSTALADOR - CIERRE DE CAJA (Japain SAN)'
Write-Host '=================================================='

Paso 'Buscando Python de 32 bits'
$py = Buscar-Python32
if ($py) {
    Ok "Encontrado: $py"
} elseif ($SinPython) {
    throw 'No hay Python 3.10+ de 32 bits y se indico -SinPython.'
} else {
    Aviso 'No hay Python de 32 bits. Se instalara.'
    if (-not (Instalar-Python32)) { throw 'No se pudo instalar Python. Instalalo a mano (Windows installer 32-bit) desde python.org.' }
    $py = Buscar-Python32
    if (-not $py) { throw 'Python se instalo pero no lo encuentro. Cierra esta ventana y vuelve a ejecutar INSTALAR.bat.' }
    Ok "Instalado: $py"
}

Paso 'Copiando el programa'
$yaInstalado = Test-Path (Join-Path $Destino 'config.py')
$src = Obtener-Origen
$n = Copiar-Programa $src $Destino
$verTxt = ''
if (Test-Path (Join-Path $Destino 'VERSION')) { $verTxt = (Get-Content (Join-Path $Destino 'VERSION') -Raw).Trim() }
Ok "$n archivos en $Destino (version $verTxt)"
if ($yaInstalado) { Ok 'config.py existente conservado.' }

# python32.txt: el Python exacto que usaran los .bat
[IO.File]::WriteAllText((Join-Path $Destino 'python32.txt'), (Ruta-Corta $py), [Text.Encoding]::ASCII)

# Probar que el programa compila con ese Python
function Verificar-Codigo([string]$py, [string]$dir) {
    $ErrorActionPreference = 'Continue'
    $codigo = "import py_compile,glob; [py_compile.compile(f, doraise=True) for f in glob.glob(r'$dir\*.py')]; print('ok')"
    $out = & $py -c $codigo 2>&1 | Out-String
    return @{ ok = ($LASTEXITCODE -eq 0); texto = $out.Trim() }
}
$chk = Verificar-Codigo $py $Destino
if ($chk.ok) { Ok 'Codigo verificado con este Python.' } else { Aviso "Revision de codigo: $($chk.texto)" }

if (-not (Test-Path (Join-Path $Destino 'config.py'))) {
    if ($SinConfigurar) {
        Aviso 'Falta config.py: ejecuta CONFIGURAR.bat antes de usar el programa.'
    } else {
        Paso 'Configuracion del negocio'
        Push-Location $Destino
        try { & $py 'configurar.py' } finally { Pop-Location }
    }
}

if (-not $SinAccesoDirecto -and $esWindows) {
    Paso 'Acceso directo'
    $corto = 'CIERRE'
    if (Test-Path (Join-Path $Destino 'config.py')) {
        $env:PYTHONIOENCODING = 'utf-8'
        try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
        Push-Location $Destino
        $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        try { $corto = (& $py -c 'import ajustes; print(ajustes.NOMBRE_CORTO)' 2>$null | Select-Object -First 1) } catch {}
        $ErrorActionPreference = $eap
        Pop-Location
        if (-not $corto) { $corto = 'CIERRE' }
    }
    $lnk = Crear-Acceso $Destino $corto
    Ok "Creado: $lnk"
}

Write-Host ''
Write-Host '==================================================' -ForegroundColor Green
Write-Host '   Instalacion terminada' -ForegroundColor Green
Write-Host "   Programa:     $Destino"
Write-Host '   Abrir:        acceso directo del escritorio (o ABRIR_CIERRE_CAJA.bat)'
Write-Host '   Telegram:     CONFIGURAR_TELEGRAM.bat'
Write-Host '   Actualizar:   automatico al abrir (o ACTUALIZAR.bat)'
Write-Host '==================================================' -ForegroundColor Green
