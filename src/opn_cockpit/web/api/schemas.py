"""Pydantic-Schemas fuer alle API-Routen.

Ein zentrales Modul, damit Frontend (TypeScript-Generierung spaeter
moeglich) und Tests eine Single Source of Truth haben.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


def _strip_or_none(value: str | None) -> str | None:
    """Trimmt Whitespace und mappt leere Strings auf None.

    Greift bei API-Credentials-Feldern in Device-Schemas: ein per Paste
    eingefuegter Key/Secret aus ``apikey.txt`` kann trailing newline oder
    Tabulator-Reste haben. OPNsense vergleicht bytewise, weshalb solche
    Reste zu "Authentication failed" fuehren obwohl der Wert sonst korrekt
    ist. Defensive Strip am Schema-Eingang verhindert das auch fuer
    Bulk-Import-CSV oder API-Direkt-Aufrufe.
    """
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _strip_required(value: str) -> str:
    """Strip-Variante fuer Pflichtfelder. Leerer String bleibt leer (Pydantic
    rejected ihn dann ueber min_length=1)."""
    return value.strip()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


class UnlockRequest(BaseModel):
    vault_path: str = Field(..., min_length=1, description="Absoluter Pfad zur .opnvault-Datei")
    password: str = Field(..., min_length=1)


class LoginRequest(BaseModel):
    """Multi-User-Login (POST /api/auth/login).

    Im Single-User-Mode unbenutzt. Pflicht: Username + Passwort gegen
    die zentrale User-DB.
    """

    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# User-Verwaltung (Multi-User-Mode)
# ---------------------------------------------------------------------------


class UserResponse(BaseModel):
    """Read-only User-Sicht. Kein Passwort-Hash — niemals exponieren."""

    id: int
    username: str
    role: str
    allowed_tags: list[str]
    created_at_iso: str
    last_login_at_iso: str | None
    disabled: bool
    totp_enabled: bool = False


class UserListResponse(BaseModel):
    users: list[UserResponse]


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=12)
    role: str = Field(..., pattern="^(viewer|operator|admin)$")
    allowed_tags: list[str] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    """Aenderung eines Users.

    Felder sind optional — nur was uebergeben wird, wird aktualisiert.
    Username ist absichtlich nicht aenderbar (zerstoert Audit-Spur).
    """

    role: str | None = Field(default=None, pattern="^(viewer|operator|admin)$")
    allowed_tags: list[str] | None = None
    disabled: bool | None = None


class PasswordChangeRequest(BaseModel):
    """Self-Service-Passwortwechsel des eingeloggten Users."""

    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=12)


class AdminPasswordResetRequest(BaseModel):
    """Admin-Reset: setzt das Passwort eines anderen Users.

    Kein ``current_password``-Feld — der Admin kennt das alte sowieso nicht.
    """

    new_password: str = Field(..., min_length=12)


class UnlockResponse(BaseModel):
    token: str
    vault_path: str
    vault_filename: str
    inactivity_timeout_s: int
    seconds_until_expiry: int


class TotpChallengeResponse(BaseModel):
    """Antwort auf POST /api/auth/login, wenn der User TOTP aktiviert hat.

    Schritt 1 (Passwort) war erfolgreich; der Server haelt ``challenge``
    fuer max. 5 Minuten als signiertes Token. Schritt 2 ist
    ``POST /api/auth/login/totp`` mit ``challenge`` + ``code`` (oder einem
    Backup-Code).
    """

    totp_required: bool = True
    challenge: str


class TotpLoginRequest(BaseModel):
    """Schritt 2 des Logins: TOTP-Code oder Backup-Code."""

    challenge: str = Field(..., min_length=1)
    code: str = Field(..., min_length=1, max_length=24)


class TotpEnrollResponse(BaseModel):
    """Antwort auf POST /api/users/me/totp/enroll.

    Liefert Secret + otpauth-URI + fertig gerendertes SVG des QR-Codes.
    Frontend zeigt den QR (zum Scannen) plus das Base32-Secret (Manual-
    Eingabe-Fallback). User muss anschliessend einen aktuellen Code via
    /confirm-Endpoint einreichen — erst dann wird TOTP scharf geschaltet.

    ``qr_svg`` kann leer sein, falls die Server-Side-QR-Generation
    fehlschlaegt; in dem Fall hat der Client immer noch URI + Secret.
    """

    secret_base32: str
    otpauth_uri: str
    qr_svg: str = ""
    issuer: str
    digits: int
    interval_s: int


class TotpConfirmRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=24)


class TotpConfirmResponse(BaseModel):
    """Antwort auf erfolgreichen TOTP-Confirm: Backup-Codes (einmalig).

    Diese Codes werden **nicht** wieder ausgeliefert — der User muss sie
    bei diesem Step abspeichern. Verlust = TOTP nur per Admin-Reset
    abschaltbar.
    """

    enabled: bool
    backup_codes: list[str]


class TotpDisableRequest(BaseModel):
    """Self-Service-Disable braucht aktuelles Passwort UND aktuellen
    TOTP-Code als Defense-in-Depth gegen Token-Hijack."""

    current_password: str = Field(..., min_length=1)
    code: str = Field(..., min_length=1, max_length=24)


class TotpStatusResponse(BaseModel):
    enabled: bool
    backup_codes_remaining: int


class CurrentSessionResponse(BaseModel):
    vault_path: str
    vault_filename: str
    inactivity_timeout_s: int
    seconds_until_expiry: int


# ---------------------------------------------------------------------------
# Vaults
# ---------------------------------------------------------------------------


class VaultEntry(BaseModel):
    path: str
    filename: str
    is_default: bool


class PathSuggestion(BaseModel):
    label: str
    path: str


class VaultListResponse(BaseModel):
    vaults: list[VaultEntry]
    suggested_new_path: str
    suggested_new_directory: str = ""
    suggested_new_name: str = ""
    path_suggestions: list[PathSuggestion] = []


class CreateVaultRequest(BaseModel):
    path: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class CreateVaultResponse(BaseModel):
    vault_path: str
    vault_filename: str
    token: str  # auto-unlock nach Anlegen
    inactivity_timeout_s: int
    seconds_until_expiry: int


# F5b: Tresor-Settings (Inaktivitaets-Timeout etc.)


class VaultSettingsResponse(BaseModel):
    inactivity_minutes: int
    max_workers: int
    auto_backup_before_apply: bool = True
    """v0.7: Pre-Apply-Backup an/aus. Default True bei alten Tresoren
    (siehe vault.model._settings_from_dict)."""

    backup_retention_pre_apply: int = 30
    backup_retention_scheduled: int = 90
    # v0.7 #4: Scheduled Auto-Backup
    scheduled_backup_enabled: bool = False
    scheduled_backup_interval_hours: int = 24
    # v0.7 #5: Config-Drift-Erkennung
    drift_detection_enabled: bool = False
    # v0.7 #6: Auto-Retry-Queue fuer Mobile-Racks
    auto_retry_enabled: bool = True
    auto_retry_max_hours: int = 168
    auto_retry_interval_minutes: int = 5
    # v0.9 #1: Safety-Net via On-Device-Dead-Man's-Switch (Window-Sekunden).
    # safety_net_enabled steuert ob die Checkbox im Confirm-Modal
    # ueberhaupt vorgeschlagen wird; window_s ist der Default-Wert,
    # pro Apply ueberschreibbar.
    safety_net_enabled: bool = False
    safety_net_window_s: int = 300
    # Custom-Root-CAs: nur Anzahl + Metadaten ausliefern (siehe
    # /api/settings/trusted-cas fuer Details). Der PEM-Inhalt selber
    # ist nicht "secret" - das sind oeffentliche Zertifikate - aber
    # er ist sperrig und im Settings-GET-Roundtrip unnoetig.
    trusted_ca_count: int = 0
    # v0.12 SMTP-Zustand: nur "an/aus" + Host — Details holen sich UI
    # ueber /settings/smtp separat, damit das grosse Settings-GET
    # kompakt bleibt.
    smtp_enabled: bool = False
    smtp_host: str = ""


class SmtpSettingsResponse(BaseModel):
    """Vollstaendige SMTP-Konfig fuer das Settings-Modal.

    Password ist immer als ``***`` maskiert wenn ein Wert gespeichert ist,
    sonst leer. PUT mit ``password="***"`` uebernimmt den gespeicherten
    Wert, jeder andere Wert ueberschreibt.
    """

    enabled: bool = False
    host: str = ""
    port: int = 587
    tls_mode: str = "starttls"
    username: str = ""
    password: str = ""
    from_addr: str = ""
    default_recipients: list[str] = Field(default_factory=list)
    connect_timeout_s: float = 15.0


class SmtpSettingsUpdateRequest(BaseModel):
    """PUT-Body fuer /settings/smtp."""

    enabled: bool = False
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    tls_mode: str = Field(default="starttls")
    username: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=1024)
    from_addr: str = Field(default="", max_length=320)
    default_recipients: list[str] = Field(default_factory=list, max_length=32)
    connect_timeout_s: float = Field(default=15.0, ge=1.0, le=120.0)

    @field_validator("tls_mode")
    @classmethod
    def _check_tls_mode(cls, value: str) -> str:
        v = (value or "").strip().lower()
        if v not in ("starttls", "tls", "none"):
            msg = "tls_mode muss 'starttls', 'tls' oder 'none' sein"
            raise ValueError(msg)
        return v

    @field_validator("default_recipients")
    @classmethod
    def _clean_recipients(cls, recipients: list[str]) -> list[str]:
        out: list[str] = []
        for r in recipients:
            v = (r or "").strip()
            if not v:
                continue
            # Minimal-Check — kein full RFC5322-Parser, aber "@" muss drin sein.
            if "@" not in v or len(v) > 320:
                msg = f"Ungueltige E-Mail-Adresse: {v}"
                raise ValueError(msg)
            out.append(v)
        return out


class SmtpTestRequest(BaseModel):
    """POST-Body fuer /settings/smtp/test — schickt eine Test-Mail an eine
    frei waehlbare Adresse, ohne die gespeicherte Config zu aendern."""

    to: str = Field(..., min_length=3, max_length=320)

    @field_validator("to")
    @classmethod
    def _check_to(cls, value: str) -> str:
        v = value.strip()
        if "@" not in v:
            msg = "Ungueltige E-Mail-Adresse"
            raise ValueError(msg)
        return v


class SmtpTestResponse(BaseModel):
    ok: bool
    detail: str = ""


class TrustedCaEntry(BaseModel):
    """Metadaten zu einem hinterlegten Root-CA-Eintrag.

    Wird vom Trust-Store-Endpoint geliefert. Der PEM-Inhalt ist
    nicht geheim (das sind public roots), wird aber bewusst NICHT in
    der Liste mitgegeben — UI-Display + Loeschen brauchen nur die
    Metadaten + den Fingerprint als Identifier.
    """

    fingerprint_sha256: str
    """Hex-Fingerprint (uppercase, mit ':'-Trennzeichen), z. B.
    ``AA:BB:CC:..``. Eindeutiger Schluessel beim Loeschen."""

    subject_cn: str
    issuer_cn: str
    not_before_iso: str
    not_after_iso: str
    days_until_expiry: int | None
    is_ca: bool
    """True wenn das Cert CA-Bit gesetzt hat (BasicConstraints). False
    bei End-Entity-Certs - die taugen technisch nicht als Trust-Anchor,
    werden aber dennoch akzeptiert (manche selbstsigned-Setups setzen
    das CA-Bit nicht; ssl.SSLContext akzeptiert sie trotzdem)."""

    self_signed: bool


class TrustedCaListResponse(BaseModel):
    entries: list[TrustedCaEntry]


class TrustedCaCreateRequest(BaseModel):
    """Neuer Trust-Eintrag - User uebergibt einen oder mehrere PEM-Blocks."""

    pem: str = Field(..., min_length=1, max_length=200000)
    """PEM-Block(s). Mehrere ``-----BEGIN CERTIFICATE-----``-Bloecke
    werden alle einzeln eingelesen und einzeln im Vault gespeichert."""


class ServerTlsStatusResponse(BaseModel):
    """Status des Server-eigenen HTTPS-Zertifikats (App-weit).

    ``cert_type`` unterscheidet:
    - ``custom``: vom User importiertes Cert (Let's Encrypt, interne CA).
    - ``auto``: automatisch von Cockpit generiertes Self-Signed.
    - ``none``: kein Cert aktiv (HTTP-Fallback via OPNCOCKPIT_ALLOW_HTTP=1).
    """

    enabled: bool
    cert_path: str
    key_path: str
    cert_subject_cn: str
    cert_not_after_iso: str
    cert_days_until_expiry: int | None
    requires_restart: bool = False
    warnings: list[str] = Field(default_factory=list)
    # v0.10 HTTPS-by-default
    cert_type: str = "none"  # "custom" | "auto" | "none"
    fingerprint_sha256: str = ""
    auto_cert_available: bool = False
    auto_cert_fingerprint: str = ""


class ServerTlsUploadRequest(BaseModel):
    """Hochgeladenes PEM-Material fuer das Cockpit-eigene HTTPS."""

    cert_pem: str = Field(..., min_length=1, max_length=200000)
    """Server-Zertifikat. Bei Chain: Fullchain hier reinpasten (Cert,
    dann Intermediate, dann Root)."""

    key_pem: str = Field(..., min_length=1, max_length=200000)
    """Privater Server-Key. PKCS#1, PKCS#8, EC, beides PEM."""


class TlsExpiryStateResponse(BaseModel):
    """Zustand des aktiven Server-Certs fuer UI-Banner-Polling.

    ``status`` ist einer von: ``ok``, ``warn`` (≤30 d), ``critical``
    (≤7 d), ``expired`` (≤0 d). Wenn kein Cert aktiv ist (HTTP-Fallback),
    ist ``cert_type=none`` und ``status=ok`` (kein Banner).
    """

    status: str = "ok"
    cert_type: str = "none"
    days_left: int | None = None
    not_after_iso: str = ""
    fingerprint_sha256: str = ""
    subject_cn: str = ""
    last_checked_iso: str = ""
    auto_restart_scheduled: bool = False


class ServerRestartResponse(BaseModel):
    """Antwort auf POST /api/server/restart."""

    status: str = "scheduled"
    mode: str = "dev"
    message: str = ""


class TrustedCaInspectResponse(BaseModel):
    """Antwort vom /inspect-Endpoint - reine Preview, schreibt nichts."""

    entries: list[TrustedCaEntry]
    parse_errors: list[str]
    """Pro nicht parsbarem PEM-Block ein Hint-String (Format/Fehler)."""


class VaultSettingsUpdateRequest(BaseModel):
    inactivity_minutes: int = Field(..., ge=1, le=240)
    auto_backup_before_apply: bool | None = None
    """Wenn None bleibt der bestehende Wert; sonst wird er gesetzt."""

    backup_retention_pre_apply: int | None = Field(default=None, ge=1, le=500)
    backup_retention_scheduled: int | None = Field(default=None, ge=1, le=500)
    # v0.7 #4
    scheduled_backup_enabled: bool | None = None
    scheduled_backup_interval_hours: int | None = Field(default=None, ge=1, le=168)
    """1h..7d Intervall. Werte < 1h verbietet auch der Scheduler intern."""
    # v0.7 #5
    drift_detection_enabled: bool | None = None
    # v0.7 #6
    auto_retry_enabled: bool | None = None
    auto_retry_max_hours: int | None = Field(default=None, ge=1, le=720)
    """1h..30d. Defaults 168h (7 Tage)."""
    auto_retry_interval_minutes: int | None = Field(default=None, ge=1, le=120)
    # v0.9 #1: Safety-Net Window (Sekunden bis daemon(8) auf der Box feuert).
    # 60s..3600s; Default 300s (5min) - genug fuer mehrere Subsysteme +
    # Reconfigure-Reserve.
    safety_net_window_s: int | None = Field(default=None, ge=60, le=3600)


# F5a: Master-Passwort des aktiven Tresors aendern


class ChangeVaultPasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=12)
    new_password_repeat: str = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Inventar
# ---------------------------------------------------------------------------


class DeviceResponse(BaseModel):
    """Read-only Geraete-Sicht fuer das Frontend.

    NIEMALS API-Key/Secret/SSH-Key durchreichen. Der Frontend-Client soll
    keine Klartext-Credentials sehen.
    """

    id: str
    name: str
    host: str
    port: int
    tls_verify: bool
    tags: list[str]
    descr: str
    ssh_enabled: bool = False
    ssh_host: str = ""
    ssh_port: int = 22
    ssh_user: str = ""
    ssh_key_present: bool = False
    """True wenn ein Private-Key im Tresor hinterlegt ist. Wert NICHT
    durchreichen - nur die Anwesenheit fuer das UI-Badge."""
    maintenance: bool = False
    """Wartungsmodus: Geraet wird von Heartbeat + Scheduled Backups +
    Drift-Check + Update-Check ausgeschlossen."""


class TagSummary(BaseModel):
    name: str
    count: int


class InventoryResponse(BaseModel):
    devices: list[DeviceResponse]
    tags: list[TagSummary]


class DeviceImportResponse(BaseModel):
    """Ergebnis eines Bulk-Device-Imports."""

    added: list[DeviceResponse]
    skipped_existing: list[str]
    parsed_count: int


class VaultImportRequest(BaseModel):
    """Geraete aus einer fremden .opnvault-Datei in den aktiven Vault uebernehmen.

    Quelle wird mit ``source_password`` entsperrt, Inhalt gelesen, Datei
    wieder geschlossen. Nur die Geraete-Stammdaten + Credentials werden
    uebernommen, Settings/Schema des aktiven Vaults bleiben unangetastet.
    Bereits vorhandene Geraete-Namen werden uebersprungen.
    """

    source_path: str = Field(..., min_length=1, description="Pfad zur Quell-.opnvault-Datei")
    source_password: str = Field(..., min_length=1, description="Master-Passwort des Quell-Vaults")


class VaultSwitchRequest(BaseModel):
    """Admin wechselt den aktiven Multi-User-Vault zur Laufzeit.

    Aktive Sessions anderer User werden invalidiert — die muessen sich
    danach neu einloggen. Der Admin behaelt sein Token; der zeigt
    danach auf den neuen Vault.
    """

    vault_path: str = Field(..., min_length=1)
    password: str = Field(..., min_length=12)
    create_if_missing: bool = Field(default=False)


class TemplateExportRequest(BaseModel):
    """Template-Export: erstellt eine Vault-Kopie mit leeren Secret-Feldern.

    ``template_password`` wird zur Verschluesselung des Templates genutzt
    — typisch ein Passwort, das der Empfaenger spaeter kennt. Kann gleich
    dem Master-Passwort sein.
    """

    template_password: str = Field(..., min_length=12)


class DeviceCreateRequest(BaseModel):
    """Anlegen eines Geraets im Tresor.

    Das Master-Passwort wird beim Unlock einmalig erfragt und in der
    Session gecached — Schreibvorgaenge brauchen es nicht erneut.
    """

    name: str = Field(..., min_length=1, max_length=120)
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(default=443, ge=1, le=65535)
    tls_verify: bool = True
    tags: list[str] = Field(default_factory=list)
    descr: str = Field(default="", max_length=500)
    api_key: str = Field(..., min_length=1, max_length=255)
    api_secret: str = Field(..., min_length=1, max_length=500)
    ssh_enabled: bool = False
    ssh_host: str = Field(default="", max_length=255)
    ssh_port: int = Field(default=22, ge=1, le=65535)
    ssh_user: str = Field(default="", max_length=80)
    ssh_private_key_pem: str = Field(default="", max_length=20000)
    maintenance: bool = False

    @field_validator("api_key", "api_secret", mode="before")
    @classmethod
    def _strip_credentials(cls, value: str) -> str:
        return _strip_required(value) if isinstance(value, str) else value


class DeviceUpdateRequest(BaseModel):
    """Aenderung eines Geraets im Tresor.

    Felder sind optional — nur was uebergeben wird, wird aktualisiert.
    ``api_key`` und ``api_secret`` bleiben unveraendert, wenn leer/weg —
    so kann der User Host/Port/Tags aendern ohne die Credentials erneut
    tippen zu muessen.
    """

    name: str | None = Field(default=None, min_length=1, max_length=120)
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    tls_verify: bool | None = None
    tags: list[str] | None = None
    descr: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=255)
    api_secret: str | None = Field(default=None, max_length=500)
    ssh_enabled: bool | None = None
    ssh_host: str | None = Field(default=None, max_length=255)
    ssh_port: int | None = Field(default=None, ge=1, le=65535)
    ssh_user: str | None = Field(default=None, max_length=80)
    ssh_private_key_pem: str | None = Field(default=None, max_length=20000)
    maintenance: bool | None = None

    @field_validator("api_key", "api_secret", mode="before")
    @classmethod
    def _strip_credentials(cls, value: str | None) -> str | None:
        return _strip_or_none(value) if isinstance(value, str) else value


class DeviceApiKeyResponse(BaseModel):
    """Antwort des Reveal-Endpunkts (nur Key, kein Secret)."""

    device_id: str
    api_key: str


class HeartbeatRequest(BaseModel):
    """Optional: Subset von Geraete-IDs probieren. Leer = alle."""

    device_ids: list[str] = Field(default_factory=list)
    timeout_s: float = Field(default=2.5, ge=0.1, le=10.0)


class HeartbeatEntry(BaseModel):
    device_id: str
    reachable: bool
    checked_at_iso: str
    maintenance: bool = False
    """True wenn das Geraet im Wartungsmodus ist — Frontend zeigt den
    eigenen Status-Dot statt rot/gruen."""


class HeartbeatResponse(BaseModel):
    results: list[HeartbeatEntry]


class ConnectionTestResponse(BaseModel):
    device_id: str
    reachable: bool
    authenticated: bool
    summary: str


# Firmware-Status (Feature: OPNsense-Version auf der Karte)


class FirmwareStatusRequest(BaseModel):
    """Optional: Subset von Geraete-IDs probieren. Leer = alle sichtbaren."""

    device_ids: list[str] = Field(default_factory=list)


class FirmwareStatusEntry(BaseModel):
    device_id: str
    reachable: bool
    authenticated: bool
    version: str
    status: str
    update_available: bool
    summary: str
    checked_at_iso: str
    new_version: str = ""
    """Zielversion eines verfuegbaren Updates, leer wenn keins ansteht."""

    status_msg: str = ""
    """OPNsense-eigene Status-Beschreibung fuer Tooltip auf der Karte."""


class FirmwareStatusResponse(BaseModel):
    results: list[FirmwareStatusEntry]


class FirmwareTriggerRequest(BaseModel):
    """Optionaler Body fuer den Firmware-Trigger-Endpoint.

    ``mode="update"`` startet nur Package-Aktualisierungen (kein Reboot).
    ``mode="upgrade"`` startet den Major-Release-Wechsel (Reboot noetig).
    Default ist ``update`` - der User muss upgrade explizit anfordern.
    """

    # `default=` ausgeschrieben statt positional: nur so erkennt der
    # Typchecker den Default und laesst `FirmwareTriggerRequest()` ohne
    # Argumente zu - genau das tut der Endpoint, wenn kein Body kommt.
    mode: str = Field(default="update", pattern="^(update|upgrade)$")


class FirmwareTriggerResponse(BaseModel):
    """Antwort auf ``POST /api/inventory/devices/{id}/firmware-update``."""

    device_id: str
    mode: str
    """``update`` oder ``upgrade``."""

    success: bool
    """True = OPNsense hat den Trigger akzeptiert. False = Fehler beim Anstossen."""

    message: str
    """Kurze User-facing Beschreibung des Ergebnisses."""

    started_at_iso: str


class FirmwareUpgradeStatusResponse(BaseModel):
    """Antwort auf ``GET /api/inventory/devices/{id}/firmware-upgrade-status``.

    ``status`` ist eine der Konstanten aus ``core.device_info``:
    ``running`` / ``done`` / ``error`` / ``unknown``. ``log`` ist die
    Roh-Log-Ausgabe von OPNsense (mehrere Zeilen) - Frontend zeigt das
    im Progress-Panel als scrollbaren Block.
    """

    device_id: str
    reachable: bool
    authenticated: bool
    status: str
    log: str
    summary: str
    checked_at_iso: str


# ---------------------------------------------------------------------------
# Firmware-Rollout (Iteration B)
# ---------------------------------------------------------------------------


class FirmwareRolloutRequest(BaseModel):
    """Startet einen Firmware-Rollout ueber mehrere Geraete.

    ``mode`` steuert ``update`` (Package-Aktualisierung) vs ``upgrade``
    (Major-Release mit Reboot).

    ``continue_on_error`` bestimmt, ob nach einem Fehler weitergemacht
    wird (True) oder der Rollout abbricht (False, Default). Ein
    kaputtes Update sollte nicht durch die gesamte Firma laufen.

    ``scheduled_start_at_ms``: Unix-Timestamp in Millisekunden fuer den
    geplanten Start (Wartungsfenster). ``None``/``0`` = sofort. Werte
    in der Vergangenheit werden als "sofort" behandelt (UI-Uhr-Skew).
    """

    device_ids: list[str] = Field(..., min_length=1, max_length=200)
    mode: str = Field(default="update", pattern="^(update|upgrade)$")
    continue_on_error: bool = False
    scheduled_start_at_ms: int | None = Field(default=None, ge=0)
    window_start_hhmm: str = Field(
        default="",
        max_length=5,
        description=(
            "Wartungsfenster-Start (HH:MM, Server-lokale Zeit). Leer = kein Fenster. "
            "Zusammen mit window_end_hhmm."
        ),
    )
    window_end_hhmm: str = Field(
        default="",
        max_length=5,
        description="Wartungsfenster-Ende (HH:MM). Leer = kein Fenster.",
    )


class FirmwareRolloutDeviceEntry(BaseModel):
    """Status eines einzelnen Geraets innerhalb eines Rollouts."""

    device_id: str
    device_name: str
    position: int
    state: str
    """queued / triggered / running / rebooting / verifying / done / failed / skipped."""

    version_before: str = ""
    target_version: str = ""
    version_after: str = ""
    started_at_ms: int = 0
    finished_at_ms: int = 0
    log: str = ""
    summary: str = ""


class FirmwareRolloutResponse(BaseModel):
    """Aktueller Rollout-Zustand fuer den UI-Banner-Poll."""

    active: bool
    """True wenn ein Rollout in ``running`` ist oder ein terminaler Rollout
    innerhalb der Report-TTL sichtbar bleibt."""

    rollout_id: str = ""
    state: str = ""
    """scheduled / running / done / failed / cancelled — leer wenn kein Rollout aktiv."""

    mode: str = ""
    initiator: str = ""
    continue_on_error: bool = False
    cancel_requested: bool = False
    created_at_ms: int = 0
    finished_at_ms: int = 0
    scheduled_start_at_ms: int = 0
    """Unix-ms Startzeitpunkt bei geplanten Rollouts, 0 wenn sofort gestartet."""

    window_start_hhmm: str = ""
    window_end_hhmm: str = ""
    paused_until_ms: int = 0
    """Nur im state='paused' relevant: wann geht das naechste Fenster auf."""

    devices: list[FirmwareRolloutDeviceEntry] = Field(default_factory=list)
    total: int = 0
    done_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0


# ---------------------------------------------------------------------------
# Cert-Inventur (v0.7 Safety-Net #3)
# ---------------------------------------------------------------------------


class CertEntryResponse(BaseModel):
    """Einzelnes OPNsense-Trust-Cert mit Ablauf-Vorberechnung."""

    uuid: str
    descr: str
    common_name: str
    issuer: str
    not_after_iso: str
    days_until_expiry: int | None
    """Negativ -> bereits abgelaufen. None -> nicht parsbar."""

    in_use: bool


class CertStatusRequest(BaseModel):
    """Optional: Subset von Geraete-IDs. Leer = alle sichtbaren."""

    device_ids: list[str] = Field(default_factory=list)


class CertStatusEntry(BaseModel):
    """Cert-Inventur eines Geraets fuer die Batch-Antwort."""

    device_id: str
    reachable: bool
    authenticated: bool
    summary: str
    checked_at_iso: str
    certs: list[CertEntryResponse]
    soonest_days: int | None
    """Geringste Tagesanzahl bis Ablauf - fuer Kachel-Badge."""


class CertStatusResponse(BaseModel):
    results: list[CertStatusEntry]


# ---------------------------------------------------------------------------
# Config-Drift (v0.7 Safety-Net #5)
# ---------------------------------------------------------------------------


class DriftStatusRequest(BaseModel):
    """Optional Subset von Device-IDs. Leer = alle sichtbaren."""

    device_ids: list[str] = Field(default_factory=list)


class DriftStatusEntry(BaseModel):
    """Drift-Status eines Geraets fuer die Batch-Antwort."""

    device_id: str
    reachable: bool
    authenticated: bool
    summary: str
    checked_at_iso: str
    has_baseline: bool
    """True wenn lokal mindestens ein Backup existiert das wir als Baseline
    vergleichen koennten. False -> Drift nicht ermittelbar."""

    drift_detected: bool | None
    """True/False wenn baseline existiert; None wenn ``has_baseline`` False."""

    baseline_backup_id: str = ""
    baseline_backup_iso: str = ""
    baseline_trigger: str = ""


class DriftStatusResponse(BaseModel):
    results: list[DriftStatusEntry]


# ---------------------------------------------------------------------------
# Config-Compare (v0.7+ Multi-Site-Sync)
# ---------------------------------------------------------------------------


class CompareRequest(BaseModel):
    """N Geraete + Subsystem zum Vergleichen."""

    device_ids: list[str] = Field(..., min_length=2)
    subsystem: str = Field(
        ...,
        pattern=r"^(aliases|routes|rules|unbound|unbound-domains|unbound-forwards)$",
    )
    """Unterstuetzte Subsysteme: aliases, routes, rules, unbound (Host-
    Overrides), unbound-domains (Domain-Overrides), unbound-forwards
    (Query-Forwards / Abfrage-Weiterleitungen)."""


class CompareCellResponse(BaseModel):
    device_id: str
    status: str  # "present" | "absent" | "unreachable"
    type: str = ""
    content_fingerprint: str = ""
    content_count: int = 0
    description: str = ""
    content: list[str] = Field(default_factory=list)
    """Sortierte Liste der Alias-Eintraege. Wird im Detail-Aufklapp im UI
    angezeigt damit der Admin pruefen kann was synct wird, bevor er klickt."""


class CompareRowResponse(BaseModel):
    name: str
    uniform: bool
    cells: list[CompareCellResponse]


class CompareColumnInfo(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str


class CompareResponse(BaseModel):
    subsystem: str
    columns: list[CompareColumnInfo]
    rows: list[CompareRowResponse]
    summary: str
    checked_at_iso: str


class SyncAliasRequest(BaseModel):
    """Sync-Aktion: pull Alias vom Master, pushe Plan zu Targets."""

    master_device_id: str = Field(..., min_length=1)
    target_device_ids: list[str] = Field(..., min_length=1)
    alias_name: str = Field(..., min_length=1)


class SyncAliasResponse(BaseModel):
    plan_id: str
    alias_name: str
    target_count: int
    source_summary: str
    """Kurzfassung was als Master uebernommen wurde."""


class SyncUnboundHostRequest(BaseModel):
    """Sync-Aktion fuer Unbound-Host-Overrides: pull vom Master, pushe Plan
    zu Targets.

    Identitaet ist ``display_name`` = ``f"{host}.{domain}"`` (der Row-Key
    aus der Compare-Matrix). Server splittet das beim Match gegen die
    Master-Eintraege — die echten host/domain-Felder werden aus dem
    Master-Item gezogen, nicht aus dem display_name geparst.
    """

    master_device_id: str = Field(..., min_length=1)
    target_device_ids: list[str] = Field(..., min_length=1)
    display_name: str = Field(..., min_length=1)


class SyncUnboundHostResponse(BaseModel):
    plan_id: str
    host: str
    domain: str
    target_count: int
    source_summary: str


class AliasEntryResponse(BaseModel):
    name: str
    type: str
    content: list[str]
    description: str
    content_fingerprint: str


class DeviceAliasesResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    aliases: list[AliasEntryResponse]
    checked_at_iso: str


class RouteEntryResponse(BaseModel):
    """Einzelne statische Route eines Geraets, sortierbar fuer die UI."""

    network: str
    gateway: str
    descr: str
    disabled: bool


class DeviceRoutesResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    routes: list[RouteEntryResponse]
    checked_at_iso: str


class UnboundHostEntryResponse(BaseModel):
    """Ein Unbound-Host-Override mit Live-UUID aus searchHostOverride."""

    uuid: str
    enabled: bool
    host: str
    domain: str
    server: str
    description: str


class DeviceUnboundHostsResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    hosts: list[UnboundHostEntryResponse]
    checked_at_iso: str


class UnboundDomainEntryResponse(BaseModel):
    """Ein Unbound-Domain-Override (Weiterleitung): Domain -> Resolver.

    Live-UUID zum Andocken an CRUD-Plan-Endpoints (Edit / Delete).
    """

    uuid: str
    enabled: bool
    domain: str
    server: str
    description: str


class DeviceUnboundDomainsResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    domains: list[UnboundDomainEntryResponse]
    checked_at_iso: str


class UnboundForwardEntryResponse(BaseModel):
    """Ein Unbound-Query-Forward (DoT/DoH/Plain).

    ``domain`` ist leer fuer "alle Queries" (globaler Forward), sonst die
    Ziel-Domain (selektives Forwarding). ``server`` ist die Resolver-IP,
    ``type`` typisch ``forward``/``dot``/``doh``.
    """

    uuid: str
    enabled: bool
    domain: str
    server: str
    port: int
    type: str
    verify: str
    description: str


class DeviceUnboundForwardsResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    forwards: list[UnboundForwardEntryResponse]
    checked_at_iso: str


class RuleEntryResponse(BaseModel):
    """Eine Firewall-Filter-Regel mit Live-UUID fuer Edit/Delete."""

    uuid: str
    enabled: bool
    action: str
    interface: str
    direction: str
    ipprotocol: str
    protocol: str
    source_net: str
    source_port: str
    source_not: bool
    destination_net: str
    destination_port: str
    destination_not: bool
    gateway: str
    log: bool
    description: str
    sequence: int | None = None


class DeviceRulesResponse(BaseModel):
    device_id: str
    device_name: str
    reachable: bool
    summary: str
    rules: list[RuleEntryResponse]
    checked_at_iso: str


# ---------------------------------------------------------------------------
# Backups (v0.7 Safety-Nets)
# ---------------------------------------------------------------------------


class BackupResponse(BaseModel):
    """Metadaten eines lokal gespeicherten Backups."""

    id: str
    device_id: str
    timestamp_utc: str
    trigger: str
    size_bytes: int
    size_compressed: int
    sha256: str
    related_plan_id: str = ""
    device_name_at_creation: str = ""


class BackupListResponse(BaseModel):
    """Liste der lokal gespeicherten Backups eines Geraets, neueste zuerst."""

    device_id: str
    backups: list[BackupResponse]


# ---------------------------------------------------------------------------
# Plan / Apply
# ---------------------------------------------------------------------------


class RoutePlanRequest(BaseModel):
    """Plan-Erzeugung fuer eine neue statische Route ueber 1..N Geraete."""

    network: str = Field(..., min_length=1, max_length=100)
    gateway: str = Field(..., min_length=1, max_length=120)
    descr: str = Field(default="", max_length=200)
    disabled: bool = False
    target_device_ids: list[str] = Field(..., min_length=1)


class AliasPlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Alias (create oder append)."""

    name: str = Field(..., min_length=1, max_length=120)
    type: str = Field(..., min_length=1, max_length=40)
    content: list[str] = Field(..., min_length=1)
    descr: str = Field(default="", max_length=200)
    merge_mode: str = Field(default="create", pattern="^(create|append)$")
    target_device_ids: list[str] = Field(..., min_length=1)


class AliasUpdatePlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Alias-Edit (vorhandenen Alias modifizieren)."""

    name: str = Field(..., min_length=1, max_length=120)
    type: str = Field(..., min_length=1, max_length=40)
    content: list[str] = Field(..., min_length=1)
    descr: str = Field(default="", max_length=200)
    target_device_ids: list[str] = Field(..., min_length=1)


class AliasDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Alias-Delete (vorhandenen Alias entfernen)."""

    name: str = Field(..., min_length=1, max_length=120)
    target_device_ids: list[str] = Field(..., min_length=1)


class RouteUpdatePlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Route-Edit (vorhandene Route modifizieren).

    Identitaet bleibt (network, gateway); descr und disabled sind editierbar.
    """

    network: str = Field(..., min_length=1, max_length=100)
    gateway: str = Field(..., min_length=1, max_length=120)
    descr: str = Field(default="", max_length=200)
    disabled: bool = False
    target_device_ids: list[str] = Field(..., min_length=1)


class RouteDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Route-Delete (vorhandene Route entfernen)."""

    network: str = Field(..., min_length=1, max_length=100)
    gateway: str = Field(..., min_length=1, max_length=120)
    target_device_ids: list[str] = Field(..., min_length=1)


class _RulePayloadBase(BaseModel):
    """Gemeinsame Felder von Rule-Add und Rule-Update."""

    enabled: bool = True
    action: str = Field(default="pass", pattern="^(pass|block|reject)$")
    interface: str = Field(..., min_length=1, max_length=80)
    direction: str = Field(default="in", pattern="^(in|out)$")
    ipprotocol: str = Field(default="inet", pattern="^(inet|inet6)$")
    protocol: str = Field(default="any", max_length=20)
    source_net: str = Field(default="any", max_length=120)
    source_port: str = Field(default="", max_length=80)
    source_not: bool = False
    destination_net: str = Field(default="any", max_length=120)
    destination_port: str = Field(default="", max_length=80)
    destination_not: bool = False
    gateway: str = Field(default="", max_length=120)
    log: bool = False
    description: str = Field(default="", max_length=200)
    sequence: int | None = Field(default=None, ge=1, le=100000)


class RulePlanRequest(_RulePayloadBase):
    """Plan-Erzeugung fuer einen neuen Filter-Regel-Eintrag auf 1..N Geraeten."""

    target_device_ids: list[str] = Field(..., min_length=1)


class RuleUpdatePlanRequest(_RulePayloadBase):
    """Plan-Erzeugung fuer einen Filter-Regel-Edit.

    UUID identifiziert die zu editierende Regel; die UI liest sie aus
    der Live-Liste und schickt sie zurueck.
    """

    uuid: str = Field(..., min_length=1, max_length=64)
    target_device_ids: list[str] = Field(..., min_length=1)


class RuleDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer einen Filter-Regel-Delete."""

    uuid: str = Field(..., min_length=1, max_length=64)
    target_device_ids: list[str] = Field(..., min_length=1)


class _UnboundHostPayloadBase(BaseModel):
    enabled: bool = True
    host: str = Field(..., min_length=1, max_length=120)
    domain: str = Field(..., min_length=1, max_length=180)
    server: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)


class UnboundHostPlanRequest(_UnboundHostPayloadBase):
    """Plan-Erzeugung fuer einen neuen Unbound-Host-Override."""

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundHostUpdatePlanRequest(_UnboundHostPayloadBase):
    """Plan-Erzeugung fuer einen Unbound-Host-Override-Edit.

    Identitaet = (host, domain). Server + Beschreibung + Enabled-Flag
    sind editierbar; host/domain bleiben.
    """

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundHostDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer Unbound-Host-Override-Delete."""

    host: str = Field(..., min_length=1, max_length=120)
    domain: str = Field(..., min_length=1, max_length=180)
    target_device_ids: list[str] = Field(..., min_length=1)


class _UnboundDomainPayloadBase(BaseModel):
    """Gemeinsame Felder eines Domain-Override-Add/Update-Plans."""

    enabled: bool = True
    domain: str = Field(..., min_length=1, max_length=180)
    server: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)


class UnboundDomainPlanRequest(_UnboundDomainPayloadBase):
    """Plan-Erzeugung fuer einen neuen Unbound-Domain-Override."""

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundDomainUpdatePlanRequest(_UnboundDomainPayloadBase):
    """Plan-Erzeugung fuer einen Unbound-Domain-Override-Edit.

    Identitaet = ``domain``. Server, Beschreibung und Enabled-Flag sind
    editierbar; die Domain selbst bleibt fest (fuer Rename bitte
    Delete + neuer Add).
    """

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundDomainDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer Unbound-Domain-Override-Delete."""

    domain: str = Field(..., min_length=1, max_length=180)
    target_device_ids: list[str] = Field(..., min_length=1)


class _UnboundForwardPayloadBase(BaseModel):
    """Gemeinsame Felder eines Query-Forward-Add/Update-Plans."""

    enabled: bool = True
    domain: str = Field(default="", max_length=180)  # leer = "alle Queries"
    server: str = Field(..., min_length=1, max_length=80)
    port: int = Field(default=53, ge=1, le=65535)
    type: str = Field(default="forward", min_length=1, max_length=16)
    verify: str = Field(default="", max_length=180)  # DoT: Server-Name-Verify
    description: str = Field(default="", max_length=200)


class UnboundForwardPlanRequest(_UnboundForwardPayloadBase):
    """Plan-Erzeugung fuer einen neuen Query-Forward."""

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundForwardUpdatePlanRequest(_UnboundForwardPayloadBase):
    """Plan-Erzeugung fuer einen Query-Forward-Edit.

    Identitaet = ``(domain, server, port)``. Editierbar sind ``type``,
    ``verify``, ``description``, ``enabled``. Rename der Identity via
    Delete + Add.
    """

    target_device_ids: list[str] = Field(..., min_length=1)


class UnboundForwardDeletePlanRequest(BaseModel):
    """Plan-Erzeugung fuer Query-Forward-Delete."""

    domain: str = Field(default="", max_length=180)
    server: str = Field(..., min_length=1, max_length=80)
    port: int = Field(default=53, ge=1, le=65535)
    target_device_ids: list[str] = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# CSV Import/Export fuer Unbound Host-Overrides + Query-Forwards
# ---------------------------------------------------------------------------


class UnboundImportRequest(BaseModel):
    """Bulk-Import via CSV auf einem einzelnen Geraet.

    Zwei-Phasen: erst mit ``dry_run=true`` die Preview holen (Server
    berechnet welche Zeilen ADD/UPDATE/DELETE/SKIP werden), User
    bestaetigt, dann ``dry_run=false`` fuer den Apply.

    ``reconcile=true`` schaltet destruktives Loeschen ein: Eintraege die
    live existieren aber im CSV fehlen werden geloescht. Default aus.
    """

    csv_content: str = Field(..., max_length=5_000_000)
    reconcile: bool = False
    dry_run: bool = True


class UnboundImportAction(BaseModel):
    """Eine einzelne Aktion im Import-Preview / Apply-Report."""

    row_num: int
    """Zeilennummer in der CSV (Header = 1). ``0`` fuer Reconcile-Delete
    Eintraege die live existierten aber im CSV fehlten."""

    action: str
    """``add`` / ``update`` / ``delete`` / ``skip`` / ``failed``."""

    identity: str
    """User-facing Kurzbezeichnung, z. B. ``opnsense.lab.local`` oder
    ``lab.local -> 1.1.1.1:853``."""

    summary: str
    """Erklaerung fuer Preview (was passiert) bzw. Apply (was passiert ist)."""


class UnboundImportResponse(BaseModel):
    """Antwort auf ``POST /.../unbound-{hosts,forwards}/import``."""

    device_id: str
    device_name: str
    subsystem: str
    """``unbound_hosts`` oder ``unbound_forwards``."""

    reconcile: bool
    dry_run: bool
    applied: bool
    """False bei Preview, True nach erfolgtem Apply."""

    parse_errors: list[str] = Field(default_factory=list)
    """CSV-Zeilenfehler (leer wenn Format valide)."""

    actions: list[UnboundImportAction] = Field(default_factory=list)
    add_count: int = 0
    update_count: int = 0
    delete_count: int = 0
    skip_count: int = 0
    failed_count: int = 0
    executed_at_iso: str = ""
    """ISO-Timestamp beim Apply. Leer im dry_run."""


# ---------------------------------------------------------------------------
# Multi-Device-Import (v0.12): dieselbe CSV auf N Gateways in einem Rutsch
# ---------------------------------------------------------------------------


class UnboundMultiImportRequest(BaseModel):
    """Bulk-Import einer CSV auf mehrere Gateways gleichzeitig.

    Das Preview/Apply-Modell aus :class:`UnboundImportRequest` bleibt
    erhalten. Der Server ruft die bestehende Single-Device-Logik
    sequenziell pro Geraet auf und aggregiert die Reports.
    """

    device_ids: list[str] = Field(..., min_length=1)
    subsystem: str = Field(..., description="unbound_hosts oder unbound_forwards")
    csv_content: str = Field(..., max_length=5_000_000)
    reconcile: bool = False
    dry_run: bool = True

    @field_validator("subsystem")
    @classmethod
    def _check_subsystem(cls, value: str) -> str:
        v = value.strip()
        if v not in ("unbound_hosts", "unbound_forwards"):
            msg = "subsystem muss 'unbound_hosts' oder 'unbound_forwards' sein"
            raise ValueError(msg)
        return v

    @field_validator("device_ids")
    @classmethod
    def _dedupe_device_ids(cls, ids: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for did in ids:
            key = did.strip()
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        if not out:
            msg = "device_ids darf nicht leer sein"
            raise ValueError(msg)
        return out


class UnboundMultiImportDeviceResult(BaseModel):
    """Ergebnis pro Geraet innerhalb eines Multi-Device-Imports.

    ``ok=False`` bedeutet: das Geraet konnte gar nicht bearbeitet werden
    (Zugriff, Netzwerk, Pre-Apply-Backup). In dem Fall enthaelt
    ``error_summary`` den Grund und ``report`` ist ``None``. Andere
    Geraete laufen unabhaengig weiter.
    """

    device_id: str
    device_name: str
    ok: bool
    error_summary: str = ""
    report: UnboundImportResponse | None = None


class UnboundMultiImportResponse(BaseModel):
    """Aggregierte Antwort fuer :class:`UnboundMultiImportRequest`."""

    subsystem: str
    reconcile: bool
    dry_run: bool
    applied: bool
    """False im dry_run oder wenn kein einziges Geraet applied wurde."""

    parse_errors: list[str] = Field(default_factory=list)
    """CSV-Parse-Fehler. Werden vor dem Fan-out einmal berechnet."""

    results: list[UnboundMultiImportDeviceResult] = Field(default_factory=list)

    total_devices: int = 0
    ok_device_count: int = 0
    failed_device_count: int = 0

    add_count: int = 0
    update_count: int = 0
    delete_count: int = 0
    skip_count: int = 0
    failed_count: int = 0
    """Aggregierte Zaehler ueber alle Geraete."""

    executed_at_iso: str = ""


# ---------------------------------------------------------------------------
# Kachel-Widgets (v0.11): CARP/HA, Interfaces, NTP
# ---------------------------------------------------------------------------


class WidgetCarpEntry(BaseModel):
    """CARP/HA-Widget-Zustand einer Box."""

    reachable: bool
    authenticated: bool
    endpoint_available: bool
    state: str
    """``ok`` / ``warn`` / ``fail`` / ``unknown``."""

    vip_count: int
    master_count: int
    backup_count: int
    init_count: int
    maintenance_mode: bool
    summary: str


class WidgetInterfacesEntry(BaseModel):
    """Interfaces-Widget-Zustand einer Box."""

    reachable: bool
    authenticated: bool
    endpoint_available: bool
    state: str
    total: int
    up_count: int
    down_count: int
    down_names: list[str] = Field(default_factory=list)
    summary: str


class WidgetNtpEntry(BaseModel):
    """NTP-Widget-Zustand einer Box."""

    reachable: bool
    authenticated: bool
    endpoint_available: bool
    state: str
    system_time: str
    summary: str


class KachelWidgetsEntry(BaseModel):
    """Aggregierte Widgets fuer eine einzelne Kachel."""

    device_id: str
    checked_at_iso: str
    carp: WidgetCarpEntry
    interfaces: WidgetInterfacesEntry
    ntp: WidgetNtpEntry


class KachelWidgetsRequest(BaseModel):
    """Batch-Abfrage der Kachel-Widgets fuer mehrere Geraete.

    Wenn ``device_ids`` leer/nicht gesetzt ist, sammeln wir alle
    sichtbaren Geraete des Users. Gefaehrlich bei sehr grossem Inventar —
    Cockpit uebergibt sonst typisch nur die aktuell sichtbaren Karten.
    """

    device_ids: list[str] | None = None


class KachelWidgetsResponse(BaseModel):
    results: list[KachelWidgetsEntry]


# ---------------------------------------------------------------------------
# Interfaces-Detail (v0.11 Device-Modal-Tab)
# ---------------------------------------------------------------------------


class InterfaceDetailEntry(BaseModel):
    """Ein physisches Interface eines Geraets mit vollem Detail-Set."""

    identifier: str
    description: str
    device: str
    enabled: bool
    """Admin-Status (Config-Ebene)."""

    link_up: bool
    """Link-Status (Physik-Ebene)."""

    status_raw: str
    """OPNsense's Roh-Status-Wort fuer Tooltip."""

    ipv4: str
    ipv4_subnetbits: int
    ipv6: str
    ipv6_subnetbits: int
    mtu: str
    macaddr: str
    media: str
    bytes_received: int = 0
    bytes_transmitted: int = 0
    packets_received: int = 0
    packets_transmitted: int = 0


class DeviceInterfacesResponse(BaseModel):
    """Antwort auf ``GET /api/inventory/devices/{id}/interfaces``."""

    device_id: str
    device_name: str
    reachable: bool
    summary: str
    interfaces: list[InterfaceDetailEntry] = Field(default_factory=list)
    checked_at_iso: str


class InterfaceReloadResponse(BaseModel):
    """Antwort auf ``POST /api/inventory/devices/{id}/interfaces/{identifier}/reload``.

    Analog zum Reload eines Dienstes: OPNsense's ``reloadInterface``-
    Endpoint restart den Interface-Stack (down + up), ohne die
    Config-XML zu aendern. Anwendungsfall: nach Kabel-Wechsel wenn
    das OS den Link nicht selbst wiederfindet, oder um schnell einen
    DHCP-Lease-Refresh anzustossen.
    """

    device_id: str
    device_name: str
    identifier: str
    ok: bool
    message: str
    triggered_at_iso: str


class PlannedActionResponse(BaseModel):
    device_id: str
    device_name: str
    device_host: str
    diff_kind: str
    diff_summary: str
    payload_masked: dict[str, object]


class PlanResponse(BaseModel):
    plan_id: str
    action: str
    subsystem: str
    created_at_utc: str
    target_count: int
    to_apply_count: int
    skip_count: int
    actions: list[PlannedActionResponse]


class PlanSummary(BaseModel):
    plan_id: str
    action: str
    subsystem: str
    created_at_utc: str
    target_count: int


class PlanListResponse(BaseModel):
    plans: list[PlanSummary]


class DeviceResultResponse(BaseModel):
    device_id: str
    device_name: str
    status: str
    short_message: str
    error_kind: str | None = None
    failed_phase: str | None = None
    duration_ms: int


class RolloutReportResponse(BaseModel):
    plan_id: str
    action: str
    subsystem: str
    total: int
    successes: int
    failures: int
    skipped: int
    results: list[DeviceResultResponse]


class ApplyRequest(BaseModel):
    """Optionaler Body fuer Apply: nur eine Untermenge der Geraete ausrollen.

    Wird beim Retry-Pfad genutzt - User schickt die fehlgeschlagenen
    device_ids und der Server wiederholt den Plan nur fuer die.

    ``safety_net`` aktiviert den On-Device-Dead-Man's-Switch:
    Cockpit pushed vor dem Apply die Pre-Apply-XML auf die Box und
    startet einen daemon(8)-Timer. Nach erfolgreichem Apply disarmt
    Cockpit den Timer; wenn das nicht klappt (Lockout), feuert der
    Timer von selbst und die Box rollt zurueck + rebootet.
    """

    device_ids: list[str] | None = None
    safety_net: bool = False
    safety_net_window_s: int | None = Field(default=None, ge=60, le=3600)


class SafetyNetEntryResponse(BaseModel):
    """Ein Eintrag aus dem SafetyNetWatcher (Pending-Disarm / Fire-Detection).

    ``status`` ist eine der folgenden Strings:
    - ``pending_disarm`` - Cockpit versucht weiterhin SSH-Cleanup
    - ``disarmed_late`` - Watcher hat im Hintergrund disarmt
    - ``fire_detected`` - Dead-Man hat auf der Box ausgeloest
    - ``expired_unresolved`` - Window vorbei, kein Marker gefunden
    """

    plan_id: str
    device_id: str
    device_name: str
    jobid: str
    armed_at_ms: int
    window_s: int
    status: str
    last_summary: str
    resolved_at_ms: int = 0


class SafetyNetStatusResponse(BaseModel):
    entries: list[SafetyNetEntryResponse]


class SafetyNetTestResponse(BaseModel):
    """Resultat eines Safety-Net-Tests vom Host-Modal."""

    success: bool
    summary: str
    failed_step: str = ""


class OutstandingDeviceEntry(BaseModel):
    """Pro Geraet: Anzahl + Liste der Plaene mit ausstehenden Aktionen."""

    device_id: str
    device_name: str
    outstanding_count: int
    plans: list[str]  # Plan-IDs, neueste zuerst


class OutstandingResponse(BaseModel):
    devices: list[OutstandingDeviceEntry]


# ---------------------------------------------------------------------------
# Auto-Retry-Watcher
# ---------------------------------------------------------------------------


class RetryScheduleRequest(BaseModel):
    """Startet einen Auto-Retry fuer einen Plan + Geraete-IDs."""

    plan_id: str = Field(..., min_length=1)
    device_ids: list[str] = Field(..., min_length=1)
    interval_s: int = Field(default=180, ge=30, le=3600)
    max_duration_s: int = Field(default=3600, ge=60, le=86400)


class RetryJobResponse(BaseModel):
    plan_id: str
    device_ids: list[str]
    attempts: int
    last_failure_count: int
    started_at_ms: int
    next_attempt_at_ms: int
    paused: bool


class RetryStatusResponse(BaseModel):
    jobs: list[RetryJobResponse]


# ---------------------------------------------------------------------------
# Profile (Templates)
# ---------------------------------------------------------------------------


class ProfileResponse(BaseModel):
    id: str
    name: str
    action: str
    subsystem: str
    default_selector: str
    spec: dict[str, object]


class ProfileListResponse(BaseModel):
    profiles: list[ProfileResponse]


class ProfileCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    action: str = Field(..., min_length=1, max_length=40)
    subsystem: str = Field(..., min_length=1, max_length=40)
    default_selector: str = Field(default="all", min_length=1, max_length=120)
    spec: dict[str, object]


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


class GatewaySummaryResponse(BaseModel):
    name: str
    address: str
    status: str


class AliasSummaryResponse(BaseModel):
    name: str
    type: str
    descr: str


class GatewayDiscoveryResponse(BaseModel):
    device_id: str
    gateways: list[GatewaySummaryResponse]


class AliasDiscoveryResponse(BaseModel):
    device_id: str
    aliases: list[AliasSummaryResponse]


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


class AuditEntryResponse(BaseModel):
    timestamp_utc: str
    actor: str
    event: str
    summary: str
    action: str | None = None
    target_device_id: str | None = None
    target_device_name: str | None = None
    target_count: int | None = None
    status: str | None = None
    error_kind: str | None = None
    failed_phase: str | None = None
    duration_ms: int | None = None
    vault_path: str | None = None


class AuditListResponse(BaseModel):
    entries: list[AuditEntryResponse]
    total: int
    truncated: bool


# ---------------------------------------------------------------------------
# Fehler
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    detail: str
    code: str | None = None
