/*
 * NightBoot - custom UEFI boot manager for Night OS
 * Built with gnu-efi. Shows a branded menu, boots Linux EFI stub kernels
 * with initrd via LINUX_EFI_INITRD_MEDIA_GUID LoadFile2 protocol.
 *
 * SPDX-License-Identifier: MIT
 */
#include <efi.h>
#include <efilib.h>

#define MAX_ENTRIES 8
#define MAX_LINE    512

typedef struct {
    CHAR16 title[128];
    CHAR16 kernel[256];
    CHAR16 initrd[256];
    CHAR16 cmdline[512];
} ENTRY;

/* Linux initrd media GUID: 5568e427-68fc-4f3d-ac74-ca555231cc68 */
static EFI_GUID gLinuxInitrdMediaGuid = {
    0x5568e427, 0x68fc, 0x4f3d,
    {0xac, 0x74, 0xca, 0x55, 0x52, 0x31, 0xcc, 0x68}
};

typedef struct {
    EFI_LOAD_FILE_PROTOCOL lf2;
    VOID  *base;
    UINTN  size;
} InitrdLf2Ctx;

static InitrdLf2Ctx *gInitrdCtx = NULL;

static EFI_STATUS EFIAPI InitrdLoadFile2(
    EFI_LOAD_FILE_PROTOCOL *This,
    EFI_DEVICE_PATH_PROTOCOL *FilePath,
    BOOLEAN BootPolicy,
    UINTN *BufferSize,
    VOID *Buffer
) {
    (void)This; (void)FilePath; (void)BootPolicy;
    if (!gInitrdCtx) return EFI_NOT_FOUND;
    if (*BufferSize < gInitrdCtx->size) {
        *BufferSize = gInitrdCtx->size;
        return EFI_BUFFER_TOO_SMALL;
    }
    CopyMem(Buffer, gInitrdCtx->base, gInitrdCtx->size);
    *BufferSize = gInitrdCtx->size;
    return EFI_SUCCESS;
}

static void SetColor(UINTN attr) { uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, attr); }
static void Clear(void) { uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut); }

static void PauseKey(void) {
    Print(L"\r\n  Press any key to return...");
    UINTN idx; EFI_INPUT_KEY key;
    uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
    uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &key);
}

static CHAR16 *AsciiToUcs(const char *s, CHAR16 *out, UINTN max) {
    UINTN i = 0;
    while (s[i] && i + 1 < max) { out[i] = (CHAR16)(unsigned char)s[i]; i++; }
    out[i] = 0;
    return out;
}

static void Trim(char *s) {
    /* trim leading */
    char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    if (p != s) {
        char *d = s; while (*p) *d++ = *p++; *d = 0;
    }
    /* trim trailing */
    int n = 0; while (s[n]) n++;
    while (n > 0 && (s[n-1] == ' ' || s[n-1] == '\t' || s[n-1] == '\r' || s[n-1] == '\n')) s[--n] = 0;
}

static BOOLEAN StartsWith(const char *s, const char *pfx) {
    while (*pfx) { if (*s++ != *pfx++) return FALSE; }
    return TRUE;
}

static EFI_STATUS ReadFile(EFI_FILE_PROTOCOL *root, const CHAR16 *path, VOID **buf, UINTN *size) {
    EFI_FILE_PROTOCOL *fh = NULL;
    EFI_STATUS st = uefi_call_wrapper(root->Open, 5, root, &fh, (CHAR16*)path, EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(st)) return st;

    EFI_GUID infoGuid = EFI_FILE_INFO_ID;
    UINTN infoSz = 0;
    uefi_call_wrapper(fh->GetInfo, 4, fh, &infoGuid, &infoSz, NULL);
    EFI_FILE_INFO *info = AllocatePool(infoSz);
    if (!info) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_OUT_OF_RESOURCES; }
    st = uefi_call_wrapper(fh->GetInfo, 4, fh, &infoGuid, &infoSz, info);
    if (EFI_ERROR(st)) { FreePool(info); uefi_call_wrapper(fh->Close, 1, fh); return st; }

    UINTN fsz = (UINTN)info->FileSize;
    FreePool(info);
    VOID *data = AllocatePool(fsz + 2);
    if (!data) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_OUT_OF_RESOURCES; }
    st = uefi_call_wrapper(fh->Read, 3, fh, &fsz, data);
    uefi_call_wrapper(fh->Close, 1, fh);
    if (EFI_ERROR(st)) { FreePool(data); return st; }
    *buf = data; *size = fsz;
    return EFI_SUCCESS;
}

static int ParseConfig(CHAR8 *buf, UINTN size, ENTRY *entries, UINTN *defaultTimeout) {
    int count = 0;
    ENTRY *cur = NULL;
    char line[MAX_LINE];
    UINTN li = 0;
    for (UINTN i = 0; i <= size; i++) {
        char c = (i < size) ? (char)buf[i] : '\n';
        if (c == '\n' || c == '\r' || li + 1 >= MAX_LINE) {
            line[li] = 0;
            Trim(line);
            if (line[0] && line[0] != '#') {
                if (StartsWith(line, "timeout=")) {
                    int t = 0; for (char *p = line + 8; *p >= '0' && *p <= '9'; p++) t = t * 10 + (*p - '0');
                    *defaultTimeout = (UINTN)t;
                } else if (StartsWith(line, "entry=")) {
                    if (count < MAX_ENTRIES) {
                        cur = &entries[count++];
                        SetMem(cur, sizeof(ENTRY), 0);
                        AsciiToUcs(line + 6, cur->title, 128);
                    } else { cur = NULL; }
                } else if (cur && StartsWith(line, "kernel=")) {
                    AsciiToUcs(line + 7, cur->kernel, 256);
                } else if (cur && StartsWith(line, "initrd=")) {
                    AsciiToUcs(line + 7, cur->initrd, 256);
                } else if (cur && StartsWith(line, "options=")) {
                    AsciiToUcs(line + 8, cur->cmdline, 512);
                }
            }
            li = 0;
            if (c == '\r' && i + 1 < size && buf[i+1] == '\n') i++;
        } else {
            line[li++] = c;
        }
    }
    return count;
}

static void DrawMenu(ENTRY *entries, int count, int sel, UINTN timeout, INTN tick) {
    Clear();
    SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\r\n");
    Print(L"  _   _ _       _     _    ____   _____ \r\n");
    Print(L" | \\ | (_) __ _| |__ | |_ / __ \\ / ____|\r\n");
    Print(L" |  \\| | |/ _` | '_ \\| __| |  | | (___  \r\n");
    Print(L" | . ` | | (_| | | | | |_| |  | |\\___ \\ \r\n");
    Print(L" | |\\  | |\\__, |_| |_|\\__|\\____/ ____) |\r\n");
    Print(L" |_| \\_|_| __/ |          NightBoot v0.1.0\r\n");
    Print(L"          |___/   custom UEFI bootloader \r\n");
    Print(L"\r\n");
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  Use Up/Down, Enter to boot, 'e' to edit cmdline, ESC for firmware.\r\n\r\n");

    for (int i = 0; i < count; i++) {
        if (i == sel) {
            SetColor(EFI_BLACK | EFI_BACKGROUND_LIGHTCYAN);
            Print(L"  > %-56s  \r\n", entries[i].title);
        } else {
            SetColor(EFI_WHITE | EFI_BACKGROUND_BLACK);
            Print(L"    %-56s  \r\n", entries[i].title);
        }
    }

    SetColor(EFI_DARKGRAY | EFI_BACKGROUND_BLACK);
    Print(L"\r\n  kernel:  %s\r\n", entries[sel].kernel);
    Print(L"  initrd:  %s\r\n", entries[sel].initrd[0] ? entries[sel].initrd : L"(none)");
    if (tick >= 0) {
        Print(L"\r\n  Auto-boot in %d s (any key to stop)...   \r\n", (int)tick);
    } else {
        Print(L"\r\n                                                    \r\n");
    }
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
}

static EFI_STATUS InstallInitrd(VOID *initrd, UINTN size, EFI_HANDLE *outHandle) {
    gInitrdCtx = AllocatePool(sizeof(InitrdLf2Ctx));
    if (!gInitrdCtx) return EFI_OUT_OF_RESOURCES;
    gInitrdCtx->base = initrd;
    gInitrdCtx->size = size;
    gInitrdCtx->lf2.LoadFile = InitrdLoadFile2;

    struct {
        VENDOR_DEVICE_PATH vendor;
        EFI_DEVICE_PATH_PROTOCOL end;
    } dp;
    SetMem(&dp, sizeof(dp), 0);
    dp.vendor.Header.Type = MEDIA_DEVICE_PATH;
    dp.vendor.Header.SubType = MEDIA_VENDOR_DP;
    dp.vendor.Header.Length[0] = sizeof(VENDOR_DEVICE_PATH) & 0xff;
    dp.vendor.Header.Length[1] = (sizeof(VENDOR_DEVICE_PATH) >> 8) & 0xff;
    CopyMem(&dp.vendor.Guid, &gLinuxInitrdMediaGuid, sizeof(EFI_GUID));
    dp.end.Type = END_DEVICE_PATH_TYPE;
    dp.end.SubType = END_ENTIRE_DEVICE_PATH_SUBTYPE;
    dp.end.Length[0] = sizeof(EFI_DEVICE_PATH_PROTOCOL) & 0xff;
    dp.end.Length[1] = 0;

    gInitrdCtx->lf2.LoadFile = InitrdLoadFile2;

    EFI_HANDLE h = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->InstallMultipleProtocolInterfaces, 6,
        &h,
        &gEfiDevicePathProtocolGuid, &dp,
        &gEfiLoadFile2ProtocolGuid, &gInitrdCtx->lf2,
        NULL);
    if (EFI_ERROR(st)) return st;
    *outHandle = h;
    return EFI_SUCCESS;
}

static EFI_STATUS BootEntry(EFI_HANDLE ImageHandle, EFI_FILE_PROTOCOL *root, ENTRY *e) {
    Clear();
    SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\r\n  NightBoot: booting '%s'\r\n\r\n", e->title);
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);

    Print(L"  [1/3] Loading kernel: %s\r\n", e->kernel);
    VOID *kbuf = NULL; UINTN ksz = 0;
    EFI_STATUS st = ReadFile(root, e->kernel, &kbuf, &ksz);
    if (EFI_ERROR(st)) { Print(L"  ERROR: kernel not found (%r)\r\n", st); PauseKey(); return st; }

    Print(L"  [2/3] Loading initrd: %s\r\n", e->initrd);
    VOID *ibuf = NULL; UINTN isz = 0;
    EFI_HANDLE initrdHandle = NULL;
    if (e->initrd[0]) {
        st = ReadFile(root, e->initrd, &ibuf, &isz);
        if (EFI_ERROR(st)) {
            Print(L"  WARN: initrd not found (%r), continuing without initrd\r\n", st);
            ibuf = NULL; isz = 0;
        } else {
            st = InstallInitrd(ibuf, isz, &initrdHandle);
            if (EFI_ERROR(st)) {
                Print(L"  WARN: initrd protocol install failed (%r)\r\n", st);
            } else {
                Print(L"  [ok] initrd protocol installed (%u bytes)\r\n", (unsigned)isz);
            }
        }
    }

    Print(L"  [3/3] Starting kernel...\r\n");

    EFI_HANDLE kernelImage = NULL;
    st = uefi_call_wrapper(BS->LoadImage, 6, FALSE, ImageHandle, NULL, kbuf, ksz, &kernelImage);
    if (EFI_ERROR(st)) {
        Print(L"  ERROR: LoadImage failed (%r)\r\n", st);
        PauseKey();
        return st;
    }

    /* Set cmdline as LoadOptions (UTF-16) */
    EFI_LOADED_IMAGE_PROTOCOL *kernelLoaded = NULL;
    st = uefi_call_wrapper(BS->HandleProtocol, 3, kernelImage, &gEfiLoadedImageProtocolGuid, (VOID**)&kernelLoaded);
    if (!EFI_ERROR(st) && kernelLoaded) {
        UINTN cmdChars = StrLen(e->cmdline) + 1;
        UINTN cmdBytes = cmdChars * sizeof(CHAR16);
        CHAR16 *cmdCopy = AllocatePool(cmdBytes);
        if (cmdCopy) {
            CopyMem(cmdCopy, e->cmdline, cmdBytes);
            kernelLoaded->LoadOptions = cmdCopy;
            kernelLoaded->LoadOptionsSize = (UINT32)cmdBytes;
        }
    }

    st = uefi_call_wrapper(BS->StartImage, 3, kernelImage, NULL, NULL);
    if (EFI_ERROR(st)) {
        Print(L"  ERROR: StartImage failed (%r)\r\n", st);
        PauseKey();
    }
    return st;
}

static void EditCmdline(ENTRY *e) {
    Clear();
    SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\r\n  Edit kernel cmdline for: %s\r\n\r\n", e->title);
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  Current: %s\r\n\r\n", e->cmdline);
    Print(L"  Type new cmdline, Enter to save, ESC to cancel.\r\n");
    Print(L"  (backspace works; max %d chars)\r\n\r\n  > ", MAX_LINE-1);

    CHAR16 buf[512];
    UINTN len = StrLen(e->cmdline);
    if (len >= 511) len = 511;
    CopyMem(buf, e->cmdline, (len + 1) * sizeof(CHAR16));
    Print(L"%s", buf);

    for (;;) {
        UINTN idx; EFI_INPUT_KEY key;
        uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
        uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &key);
        if (key.ScanCode == SCAN_ESC) return;
        if (key.UnicodeChar == CHAR_CARRIAGE_RETURN || key.UnicodeChar == L'\n') {
            buf[len] = 0;
            CopyMem(e->cmdline, buf, (len + 1) * sizeof(CHAR16));
            return;
        }
        if (key.UnicodeChar == CHAR_BACKSPACE || key.UnicodeChar == 8) {
            if (len > 0) {
                len--; buf[len] = 0;
                Print(L"\b \b");
            }
            continue;
        }
        if (key.UnicodeChar >= 32 && key.UnicodeChar < 127 && len + 1 < 511) {
            buf[len++] = key.UnicodeChar;
            buf[len] = 0;
            Print(L"%c", key.UnicodeChar);
        }
    }
}

static EFI_FILE_PROTOCOL *GetRootFs(EFI_HANDLE ImageHandle) {
    EFI_LOADED_IMAGE_PROTOCOL *loaded = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->HandleProtocol, 3, ImageHandle, &gEfiLoadedImageProtocolGuid, (VOID**)&loaded);
    if (EFI_ERROR(st)) return NULL;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs = NULL;
    st = uefi_call_wrapper(BS->HandleProtocol, 3, loaded->DeviceHandle, &gEfiSimpleFileSystemProtocolGuid, (VOID**)&fs);
    if (EFI_ERROR(st)) return NULL;
    EFI_FILE_PROTOCOL *root = NULL;
    st = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root);
    if (EFI_ERROR(st)) return NULL;
    return root;
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable) {
    InitializeLib(ImageHandle, SystemTable);

    EFI_FILE_PROTOCOL *root = GetRootFs(ImageHandle);
    if (!root) {
        Print(L"NightBoot: cannot open boot volume.\r\n");
        PauseKey();
        return EFI_NOT_FOUND;
    }

    VOID *cfgBuf = NULL; UINTN cfgSize = 0;
    EFI_STATUS st = ReadFile(root, L"\\EFI\\nightos\\boot.cfg", &cfgBuf, &cfgSize);
    if (EFI_ERROR(st)) {
        /* fallback: try \\nightos\\boot.cfg */
        st = ReadFile(root, L"\\nightos\\boot.cfg", &cfgBuf, &cfgSize);
    }

    ENTRY entries[MAX_ENTRIES];
    SetMem(entries, sizeof(entries), 0);
    UINTN timeout = 5;
    int count = 0;

    if (!EFI_ERROR(st) && cfgBuf && cfgSize > 0) {
        /* ensure null-terminated */
        CHAR8 *cfg = AllocatePool(cfgSize + 1);
        CopyMem(cfg, cfgBuf, cfgSize);
        cfg[cfgSize] = 0;
        count = ParseConfig(cfg, cfgSize, entries, &timeout);
        FreePool(cfg);
        FreePool(cfgBuf);
    }

    if (count == 0) {
        /* built-in fallback entry (ISO layout) */
        count = 1;
        StrCpy(entries[0].title,   L"Night OS (Live)");
        StrCpy(entries[0].kernel,  L"\\arch\\boot\\x86_64\\vmlinuz-linux");
        StrCpy(entries[0].initrd,  L"\\arch\\boot\\x86_64\\initramfs-linux.img");
        StrCpy(entries[0].cmdline, L"archisobasedir=arch archisosearchuuid=2026-06-01-00-00-00-00 cow_spacesize=4G copytoram=n nouveau.modeset=1 i915.modeset=1 radeon.modeset=1 nvme_load=yes");
    }

    int sel = 0;
    INTN tick = (INTN)timeout;
    BOOLEAN countdown = (timeout > 0);
    DrawMenu(entries, count, sel, timeout, tick);

    EFI_EVENT timer = NULL;
    uefi_call_wrapper(BS->CreateEvent, 5, EVT_TIMER, 0, NULL, NULL, &timer);
    uefi_call_wrapper(BS->SetTimer, 3, timer, TimerPeriodic, 10000000 /* 1s */);

    EFI_EVENT waitList[2];
    waitList[0] = ST->ConIn->WaitForKey;
    waitList[1] = timer;

    for (;;) {
        UINTN idx;
        uefi_call_wrapper(BS->WaitForEvent, 3, 2, waitList, &idx);
        if (idx == 1) {
            /* timer tick */
            if (countdown && tick >= 0) {
                DrawMenu(entries, count, sel, timeout, tick);
                if (tick == 0) {
                    BootEntry(ImageHandle, root, &entries[sel]);
                    /* if boot returned, stop countdown */
                    countdown = FALSE; tick = -1;
                    DrawMenu(entries, count, sel, timeout, tick);
                }
                tick--;
            }
            continue;
        }
        /* key */
        EFI_INPUT_KEY key;
        EFI_STATUS kst = uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &key);
        if (EFI_ERROR(kst)) continue;
        countdown = FALSE; tick = -1;

        if (key.ScanCode == SCAN_UP) {
            if (sel > 0) sel--;
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (key.ScanCode == SCAN_DOWN) {
            if (sel < count - 1) sel++;
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (key.UnicodeChar == CHAR_CARRIAGE_RETURN || key.UnicodeChar == L'\n') {
            BootEntry(ImageHandle, root, &entries[sel]);
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (key.UnicodeChar == L'e' || key.UnicodeChar == L'E') {
            EditCmdline(&entries[sel]);
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (key.ScanCode == SCAN_ESC) {
            Print(L"\r\n  Exiting NightBoot to firmware...\r\n");
            uefi_call_wrapper(BS->Stall, 1, 500000);
            return EFI_SUCCESS;
        } else {
            /* any other key just stops countdown */
            DrawMenu(entries, count, sel, timeout, tick);
        }
    }

    return EFI_SUCCESS;
}
