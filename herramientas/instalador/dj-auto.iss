; Instalador de DJ Auto. Lo compila herramientas/empacar.py, que pasa Version y Programa.
; Instala solo para el usuario, sin permisos de administrador. El programa y los datos van en carpetas distintas.
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Programa
  #define Programa "..\..\salidas\instalador\programa"
#endif

[Setup]
AppId={{6B0B5B0E-6C0B-4B7B-9C55-4F0C1C6B6D2A}
AppName=DJ Auto
AppVersion={#Version}
AppVerName=DJ Auto {#Version}
AppPublisher=DJ Auto
DefaultDirName={autopf}\DJ Auto
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=DJ-Auto-{#Version}-instalador
SetupIconFile=dj-auto.ico
UninstallDisplayIcon={app}\dj-auto.ico
UninstallDisplayName=DJ Auto
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=2
LZMAUseSeparateProcess=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"

[InstallDelete]
; Al actualizar no deben quedar mezclados archivos de dos versiones. Los datos están en otra carpeta
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\src"
Type: filesandordirs; Name: "{app}\herramientas"
Type: filesandordirs; Name: "{app}\ffmpeg"
Type: filesandordirs; Name: "{app}\licencias"

[Files]
Source: "{#Programa}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\DJ Auto"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -B -X utf8 -m dj_auto.instalado ventana"; WorkingDir: "{app}"; IconFilename: "{app}\dj-auto.ico"; AppUserModelID: "DJAuto.Ventana"
Name: "{autodesktop}\DJ Auto"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -B -X utf8 -m dj_auto.instalado ventana"; WorkingDir: "{app}"; IconFilename: "{app}\dj-auto.ico"; AppUserModelID: "DJAuto.Ventana"; Tasks: escritorio

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-I -B -X utf8 -m dj_auto.instalado ventana"; WorkingDir: "{app}"; Description: "Abrir DJ Auto"; Flags: postinstall nowait skipifsilent
Filename: "{app}\dj-auto.cmd"; Parameters: "modelos cuda"; Description: "Usar la tarjeta NVIDIA de esta PC (descarga 1,8 GB, opcional)"; Flags: postinstall nowait skipifsilent unchecked; Check: TieneNvidia

[Code]
var
  PaginaDatos: TInputDirWizardPage;
  CarpetaDatos: String;

function TieneNvidia: Boolean;
begin
  Result := FileExists(ExpandConstant('{sys}\nvidia-smi.exe'));
end;

function LeerDatos(Programa: String): String;
var
  Lineas: TArrayOfString;
begin
  Result := '';
  if LoadStringsFromFile(Programa + '\datos.txt', Lineas) and (GetArrayLength(Lineas) > 0) then
    Result := Trim(Lineas[0]);
end;

procedure InitializeWizard;
begin
  PaginaDatos := CreateInputDirPage(wpSelectDir, 'Carpeta de datos', '¿Dónde se guardan tu biblioteca, tus votos y tus ajustes?',
    'Va aparte del programa: no se pierde al actualizar ni al desinstalar. Cada canción analizada ocupa unos 150 MB, así que ' +
    'conviene un disco con espacio. Tu música no se copia ni se mueve.', False, 'DJ Auto');
  PaginaDatos.Add('');
  PaginaDatos.Values[0] := ExpandConstant('{param:DATOS|{localappdata}\DJ Auto}');
end;

procedure CurPageChanged(Pagina: Integer);
var
  Previa: String;
begin
  { Al actualizar se propone la carpeta que ya se usaba }
  if (Pagina = PaginaDatos.ID) and (ExpandConstant('{param:DATOS|}') = '') then
  begin
    Previa := LeerDatos(WizardDirValue);
    if Previa <> '' then
      PaginaDatos.Values[0] := Previa;
  end;
end;

function DentroDe(Una, Otra: String): Boolean;
begin
  Result := Pos(Lowercase(AddBackslash(Otra)), Lowercase(AddBackslash(Una))) = 1;
end;

function NextButtonClick(Pagina: Integer): Boolean;
begin
  Result := True;
  if (Pagina = PaginaDatos.ID) and (DentroDe(PaginaDatos.Values[0], WizardDirValue) or DentroDe(WizardDirValue, PaginaDatos.Values[0])) then
  begin
    SuppressibleMsgBox('La carpeta de datos debe estar fuera de la carpeta del programa.', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function ElegirDatos: String;
begin
  Result := PaginaDatos.Values[0];
  { En silencio no pasa por la página: se respeta la carpeta que ya se usaba }
  if WizardSilent and (ExpandConstant('{param:DATOS|}') = '') and (LeerDatos(ExpandConstant('{app}')) <> '') then
    Result := LeerDatos(ExpandConstant('{app}'));
end;

procedure CurStepChanged(Paso: TSetupStep);
var
  Lineas: TArrayOfString;
begin
  if Paso = ssPostInstall then
  begin
    SetArrayLength(Lineas, 1);
    Lineas[0] := ElegirDatos;
    SaveStringsToUTF8FileWithoutBOM(ExpandConstant('{app}\datos.txt'), Lineas, False);
  end;
end;

function UpdateReadyMemo(Espacio, Salto, Usuario, Carpeta, Tipo, Componentes, Grupo, Tareas: String): String;
begin
  Result := Carpeta + Salto + Salto + 'Carpeta de datos:' + Salto + Espacio + ElegirDatos;
  if Tareas <> '' then
    Result := Result + Salto + Salto + Tareas;
end;

{ ---- Desinstalar: los datos se quedan salvo que el usuario diga lo contrario }

function InitializeUninstall: Boolean;
begin
  CarpetaDatos := LeerDatos(ExpandConstant('{app}'));
  Result := True;
end;

procedure CurUninstallStepChanged(Paso: TUninstallStep);
var
  Propias: TArrayOfString;
  I: Integer;
  Borrar: Boolean;
begin
  if Paso = usUninstall then
    DeleteFile(ExpandConstant('{app}\datos.txt'));
  if (Paso <> usPostUninstall) or (CarpetaDatos = '') or not DirExists(CarpetaDatos) then
    exit;
  { En silencio no se borra nada, salvo que se pida con /BORRARDATOS=si }
  Borrar := ExpandConstant('{param:BORRARDATOS|no}') = 'si';
  if not Borrar and not UninstallSilent then
    Borrar := MsgBox('DJ Auto se desinstaló. Tus datos siguen en:' + #13#10 + CarpetaDatos + #13#10#13#10 +
     '¿Borrar también la biblioteca analizada, los votos, los ajustes y las mezclas guardadas? No se puede deshacer.' + #13#10 +
     'Tu música no se toca en ningún caso.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
  if not Borrar then
    exit;
  { Solo lo que creó el programa: si el usuario puso ahí su música u otra cosa, se queda }
  Propias := ['biblioteca', 'evaluacion', 'salidas', 'modelos', 'registros', 'cache', 'cuda', 'cuda.parcial'];
  for I := 0 to GetArrayLength(Propias) - 1 do
    DelTree(CarpetaDatos + '\' + Propias[I], True, True, True);
  DeleteFile(CarpetaDatos + '\ajustes.json');
  RemoveDir(CarpetaDatos);
end;
