/*
 * NightBoot - custom UEFI boot manager for Night OS
 * Built with gnu-efi. Shows a branded menu, boots Linux EFI stub kernels
 * with initrd via LINUX_EFI_INITRD_MEDIA_GUID LoadFile2 protocol.
 *
 * SPDX-License-Identifier: MIT
 */
#include <efi.h>
#include <efilib.h>

#define NIGHTBOOT_VER L"0.2.0"
#define MAX_ENTRIES 8
#define MAX_TITLE   96
#define MAX_PATH    256
#define MAX_CMDLINE 512
#define MAX_CFG     (64 * 1024)

typedef struct {
    CHAR16 title[MAX_TITLE];
    CHAR16 kernel[MAX_PATH];
    CHAR16 initrd[MAX_PATH];
    CHAR16 cmdline[MAX_CMDLINE];
} ENTRY;

/* LINUX_EFI_INITRD_MEDIA_GUID: 5568e427-68fc-4f3d-ac74-ca555231cc68 */
static EFI_GUID gLinuxInitrdMediaGuid = { 0x5568e427, 0x68fc, 0x4f3d, {0xac, 0x74, 0xca, 0x55, 0x52, 0x31, 0xcc, 0x68} };
static EFI_GUID gEfiLoadFile2ProtocolGuid = LOAD_FILE2_PROTOCOL;

typedef struct {
    EFI_LOAD_FILE_PROTOCOL LoadFile;
    VOID  *Initrd;
    UINTN  Size;
} INITRD_LF2;

typedef struct {
    VENDOR_DEVICE_PATH Vendor;
    EFI_DEVICE_PATH    End;
} INITRD_DP;

static EFI_STATUS EFIAPI InitrdLoadFile(
    IN EFI_LOAD_FILE_PROTOCOL *This,
    IN EFI_DEVICE_PATH *FilePath OPTIONAL,
    IN BOOLEAN BootPolicy,
    IN OUT UINTN *BufferSize,
    IN VOID *Buffer OPTIONAL
) {
    INITRD_LF2 *self = (INITRD_LF2*)This;
    (void)FilePath; (void)BootPolicy;
    if (!BufferSize || !self->Initrd) return EFI_INVALID_PARAMETER;
    if (Buffer == NULL || *BufferSize < self->Size) {
        *BufferSize = self->Size;
        return EFI_BUFFER_TOO_SMALL;
    }
    CopyMem(Buffer, self->Initrd, self->Size);
    *BufferSize = self->Size;
    return EFI_SUCCESS;
}

static VOID SetColor(UINTN attr) { uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, attr); }
static VOID Clear(VOID) { uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut); }
static VOID Pos(UINTN c, UINTN r) { uefi_call_wrapper(ST->ConOut->SetCursorPosition, 3, ST->ConOut, c, r); }

static VOID PauseKey(VOID) {
    EFI_INPUT_KEY k;
    Print(L"\r\n  Press any key to continue...");
    WaitForSingleEvent(ST->ConIn->WaitForKey, 0);
    uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k);
}

static VOID TrimAscii(char *s) {
    for (int i = 0; s[i]; i++) { if (s[i] == '\r' || s[i] == '\n') { s[i] = 0; break; } }
    int n = (int)strlena(s);
    while (n > 0 && (s[n-1] == ' ' || s[n-1] == '\t')) s[--n] = 0;
}

static BOOLEAN Starts(const char *s, const char *p) {
    while (*p) { if (*s++ != *p++) return FALSE; }
    return TRUE;
}

static VOID AsciiToU16(const char *a, CHAR16 *u, UINTN max) {
    UINTN i = 0;
    while (a[i] && i + 1 < max) { u[i] = (CHAR16)(unsigned char)a[i]; i++; }
    u[i] = 0;
}

static EFI_STATUS ReadFile(EFI_FILE_PROTOCOL *root, CHAR16 *path, VOID **buf, UINTN *size) {
    EFI_FILE_PROTOCOL *fh = NULL;
    EFI_STATUS st = uefi_call_wrapper(root->Open, 5, root, &fh, path, EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(st)) return st;

    EFI_FILE_INFO *info = NULL;
    UINTN infoSz = 0;
    st = uefi_call_wrapper(fh->GetInfo, 4, fh, &gEfiFileInfoGuid, &infoSz, NULL);
    if (st == EFI_BUFFER_TOO_SMALL) {
        info = AllocatePool(infoSz);
        st = uefi_call_wrapper(fh->GetInfo, 4, fh, &gEfiFileInfoGuid, &infoSz, info);
    }
    if (EFI_ERROR(st) || !info) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_LOAD_ERROR; }

    UINTN fsz = (UINTN)info->FileSize;
    FreePool(info);

    VOID *data = AllocatePool(fsz + 2);
    if (!data) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_OUT_OF_RESOURCES; }
    SetMem(data, fsz + 2, 0);
    UINTN rsz = fsz;
    st = uefi_call_wrapper(fh->Read, 3, fh, &rsz, data);
    uefi_call_wrapper(fh->Close, 1, fh);
    if (EFI_ERROR(st)) { FreePool(data); return st; }
    *buf = data; *size = rsz;
    return EFI_SUCCESS;
}

static INTN ParseConfig(char *buf, UINTN sz, ENTRY *entries, INTN maxE, UINTN *timeout) {
    INTN n = 0;
    UINTN i = 0;
    while (i < sz && n < maxE) {
        char line[1024];
        UINTN l = 0;
        while (i < sz && buf[i] != '\n' && l + 1 < sizeof(line)) line[l++] = buf[i++];
        if (i < sz && buf[i] == '\n') i++;
        line[l] = 0;
        TrimAscii(line);
        if (line[0] == 0 || line[0] == '#') continue;

        if (Starts(line, "timeout=")) {
            UINTN t = 0;
            for (char *p = line + 8; *p >= '0' && *p <= '9'; p++) t = t * 10 + (UINTN)(*p - '0');
            *timeout = t;
            continue;
        }
        if (Starts(line, "entry=")) {
            char *p = line + 6;
            char *parts[4] = {p, NULL, NULL, NULL};
            int pi = 0;
            for (char *q = p; *q && pi < 3; q++) {
                if (*q == '|') { *q = 0; parts[++pi] = q + 1; }
            }
            if (pi == 3) {
                AsciiToU16(parts[0], entries[n].title, MAX_TITLE);
                AsciiToU16(parts[1], entries[n].kernel, MAX_PATH);
                AsciiToU16(parts[2], entries[n].initrd, MAX_PATH);
                AsciiToU16(parts[3], entries[n].cmdline, MAX_CMDLINE);
                n++;
            }
        }
    }
    return n;
}

static VOID DrawMenu(ENTRY *entries, INTN count, INTN sel, UINTN timeout, INTN tick) {
    Clear();
    SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\r\n");
    Print(L"   _   _ _       _     _   ____              _   \r\n");
    Print(L"  | \\ | (_) __ _| |__ | |_| __ )  ___   ___ | |_ \r\n");
    Print(L"  |  \\| | |/ _` | '_ \\| __|  _ \\ / _ \\ / _ \\| __|\r\n");
    Print(L"  | |\\  | | (_| | | | | |_| |_) | (_) | (_) | |_ \r\n");
    Print(L"  |_| \\_|_|\\__, |_| |_|\\__|____/ \\___/ \\___/ \\__|\r\n");
    Print(L"            |___/                                 \r\n");
    SetColor(EFI_DARKGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  NightBoot UEFI v% s                      custom boot manager\r\n\r\n", NIGHTBOOT_VER);

    for (INTN i = 0; i < count; i++) {
        if (i == sel) {
            SetColor(EFI_BLACK | EFI_BACKGROUND_LIGHTCYAN);
            Print(L"  > %-60s \r\n", entries[i].title);
        } else {
            SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
            Print(L"    %-60s \r\n", entries[i].title);
        }
    }

    SetColor(EFI_DARKGRAY | EFI_BACKGROUND_BLACK);
    Print(L"\r\n  ----------------------------------------------------------\r\n");
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  Enter: boot    Up/Down: select    e: show cmdline    c: firmware\r\n");
    if (tick >= 0) {
        Print(L"  Auto-boot in %u s (press any key to stop)\r\n", (unsigned)tick);
    } else {
        Print(L"  Auto-boot: off\r\n");
    }
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
}

static EFI_STATUS InstallInitrd(VOID *initrd, UINTN size, EFI_HANDLE *outHandle) {
    INITRD_LF2 *lf2 = AllocateZeroPool(sizeof(INITRD_LF2));
    INITRD_DP  *dp  = AllocateZeroPool(sizeof(INITRD_DP));
    if (!lf2 || !dp) return EFI_OUT_OF_RESOURCES;

    lf2->LoadFile.LoadFile = InitrdLoadFile;
    lf2->Initrd = initrd;
    lf2->Size = size;

    dp->Vendor.Header.Type = MEDIA_DEVICE_PATH;
    dp->Vendor.Header.SubType = MEDIA_VENDOR_DP;
    dp->Vendor.Header.Length[0] = sizeof(VENDOR_DEVICE_PATH) & 0xFF;
    dp->Vendor.Header.Length[1] = (sizeof(VENDOR_DEVICE_PATH) >> 8) & 0xFF;
    CopyMem(&dp->Vendor.Guid, &gLinuxInitrdMediaGuid, sizeof(EFI_GUID));
    dp->End.Type = END_DEVICE_PATH_TYPE;
    dp->End.SubType = END_ENTIRE_DEVICE_PATH_SUBTYPE;
    dp->End.Length[0] = sizeof(EFI_DEVICE_PATH);
    dp->End.Length[1] = 0;

    EFI_HANDLE h = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->InstallMultipleProtocolInterfaces, 6,
        &h,
        &gEfiDevicePathProtocolGuid, dp,
        &gEfiLoadFile2ProtocolGuid, &lf2->LoadFile,
        NULL);
    if (EFI_ERROR(st)) { FreePool(lf2); FreePool(dp); return st; }
    *outHandle = h;
    return EFI_SUCCESS;
}

static EFI_STATUS BootEntry(EFI_HANDLE ImageHandle, EFI_FILE_PROTOCOL *root, ENTRY *e) {
    Clear();
    SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\r\n  NightBoot: booting '%s'\r\n\r\n", e->title);
    SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);

    /* Load kernel */
    Print(L"  [1/3] Loading kernel: %s\r\n", e->kernel);
    VOID *kbuf = NULL; UINTN ksz = 0;
    EFI_STATUS st = ReadFile(root, e->kernel, &kbuf, &ksz);
    if (EFI_ERROR(st)) { Print(L"  ERROR: kernel not found (%r)\r\n", st); PauseKey(); return st; }

    /* Load initrd */
    Print(L"  [2/3] Loading initrd: %s\r\n", e->initrd);
    VOID *ibuf = NULL; UINTN isz = 0;
    st = ReadFile(root, e->initrd, &ibuf, &isz);
    if (EFI_ERROR(st)) { Print(L"  ERROR: initrd not found (%r)\r\n", st); PauseKey(); return st; }

    /* Install initrd protocol */
    EFI_HANDLE initrdHandle = NULL;
    st = InstallInitrd(ibuf, isz, &initrdHandle);
    if (EFI_ERROR(st)) {
        Print(L"  WARN: initrd protocol install failed (%r), continuing\r\n", st);
        /* continue anyway; some stubs read initrd= cmdline */
    } else {
        Print(L"  [ok] initrd protocol installed (%u bytes)\r\n", (unsigned)isz);
    }

    /* Get device path of this image for LoadImage */
    EFI_LOADED_IMAGE_PROTOCOL *selfLoaded = NULL;
    st = uefi_call_wrapper(BS->HandleProtocol, 3, ImageHandle, &gEfiLoadedImageProtocolGuid, (VOID**)&selfLoaded);
    if (EFI_ERROR(st)) { Print(L"  ERROR: LoadedImage protocol (%r)\r\n", st); PauseKey(); return st; }

    Print(L"  [3/3] Starting kernel...\r\n");

    EFI_HANDLE kernelImage = NULL;
    /* Load from buffer (memory) */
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
        Print(L"  (Kernel returned or could not start. Check cmdline/path.)\r\n");
        PauseKey();
        /* uninstall initrd protocol if we installed it */
        if (initrdHandle) {
            uefi_call_wrapper(BS->UninstallMultipleProtocolInterfaces, 4,
                initrdHandle,
                &gEfiDevicePathProtocolGuid, NULL,
                &gEfiLoadFile2ProtocolGuid, NULL,
                NULL);
        }
    }
    return st;
}

static VOID LoadDefaults(ENTRY *entries, INTN *count, UINTN *timeout) {
    *count = 2;
    *timeout = 5;
    AsciiToU16("Night OS - Live (Install)", entries[0].title, MAX_TITLE);
    AsciiToU16("\\EFI\\nightos\\vmlinuz-linux", entries[0].kernel, MAX_PATH);
    AsciiToU16("\\EFI\\nightos\\initramfs-linux.img", entries[0].initrd, MAX_PATH);
    AsciiToU16(L"archisobasedir=arch archisosearchuuid=%ARCHISO_UUID% cow_spacesize=4G copytoram=n nvme_load=yes",
               entries[0].cmdline, MAX_CMDLINE); /* note: will be overwritten by config ideally */

    AsciiToU16("Night OS - Live (safe graphics)", entries[1].title, MAX_TITLE);
    AsciiToU16("\\EFI\\nightos\\vmlinuz-linux", entries[1].kernel, MAX_PATH);
    AsciiToU16("\\EFI\\nightos\\initramfs-linux.img", entries[1].initrd, MAX_PATH);
    AsciiToU16(L"archisobasedir=arch archisosearchuuid=%ARCHISO_UUID% cow_spacesize=4G nomodeset nouveau.modeset=0 i915.modeset=1 copytoram=n",
               entries[1].cmdline, MAX_CMDLINE);
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable) {
    InitializeLib(ImageHandle, SystemTable);
    ST = SystemTable;
    BS = SystemTable->BootServices;
    IH = ImageHandle;

    uefi_call_wrapper(ST->ConOut->Reset, 2, ST->ConOut, FALSE);
    uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut);
    uefi_call_wrapper(ST->ConOut->EnableCursor, 2, ST->ConOut, FALSE);

    /* Get filesystem root */
    EFI_LOADED_IMAGE_PROTOCOL *loaded = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->HandleProtocol, 3, ImageHandle, &gEfiLoadedImageProtocolGuid, (VOID**)&loaded);
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs = NULL;
    if (!EFI_ERROR(st)) {
        st = uefi_call_wrapper(BS->HandleProtocol, 3, loaded->DeviceHandle, &gEfiSimpleFileSystemProtocolGuid, (VOID**)&fs);
    }
    EFI_FILE_PROTOCOL *root = NULL;
    if (!EFI_ERROR(st) && fs) {
        st = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root);
    }
    if (EFI_ERROR(st) || !root) {
        SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
        Print(L"NightBoot: cannot open boot volume (%r)\r\n", st);
        PauseKey();
        return st;
    }

    ENTRY entries[MAX_ENTRIES];
    SetMem(entries, sizeof(entries), 0);
    INTN count = 0;
    UINTN timeout = 5;

    /* Try config paths */
    VOID *cfg = NULL; UINTN cfgSz = 0;
    CHAR16 *cfgPaths[] = { L"\\EFI\\nightos\\boot.cfg", L"\\nightboot\\boot.cfg", L"\\EFI\\BOOT\\boot.cfg", NULL };
    for (int i = 0; cfgPaths[i]; i++) {
        st = ReadFile(root, cfgPaths[i], &cfg, &cfgSz);
        if (!EFI_ERROR(st)) { break; }
        cfg = NULL; cfgSz = 0;
    }

    if (cfg && cfgSz > 0) {
        count = ParseConfig((char*)cfg, cfgSz, entries, MAX_ENTRIES, &timeout);
        FreePool(cfg);
    }

    if (count == 0) {
        LoadDefaults(entries, &count, &timeout);
    }

    INTN sel = 0;
    BOOLEAN countdown = (timeout > 0);
    INTN tick = countdown ? (INTN)timeout : -1;

    DrawMenu(entries, count, sel, timeout, tick);

    /* Event loop */
    EFI_EVENT timer = NULL;
    uefi_call_wrapper(BS->CreateEvent, 5, EVT_TIMER, 0, NULL, NULL, &timer);
    uefi_call_wrapper(BS->SetTimer, 3, timer, TimerRelative, 10000000ULL); /* 1s */

    EFI_EVENT events[2];
    events[0] = ST->ConIn->WaitForKey;
    events[1] = timer;

    for (;;) {
        UINTN idx = 0;
        st = uefi_call_wrapper(BS->WaitForEvent, 3, 2, events, &idx);
        if (EFI_ERROR(st)) continue;

        if (idx == 1) {
            /* timer tick */
            if (countdown && tick > 0) {
                tick--;
                DrawMenu(entries, count, sel, timeout, tick);
                if (tick == 0) {
                    BootEntry(ImageHandle, root, &entries[sel]);
                    /* if boot failed, stop countdown and redraw */
                    countdown = FALSE; tick = -1;
                    DrawMenu(entries, count, sel, timeout, tick);
                } else {
                    uefi_call_wrapper(BS->SetTimer, 3, timer, TimerRelative, 10000000ULL);
                }
            } else {
                /* re-arm timer harmlessly */
                uefi_call_wrapper(BS->SetTimer, 3, timer, TimerRelative, 10000000ULL);
            }
            continue;
        }

        /* key */
        EFI_INPUT_KEY k; SetMem(&k, sizeof(k), 0);
        st = uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k);
        if (EFI_ERROR(st)) continue;
        countdown = FALSE; tick = -1;

        if (k.ScanCode == SCAN_UP) {
            if (sel > 0) sel--;
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (k.ScanCode == SCAN_DOWN) {
            if (sel < count - 1) sel++;
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (k.UnicodeChar == CHAR_CARRIAGE_RETURN) {
            BootEntry(ImageHandle, root, &entries[sel]);
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (k.UnicodeChar == L'e' || k.UnicodeChar == L'E') {
            Clear();
            SetColor(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
            Print(L"\r\n  Entry: %s\r\n\r\n", entries[sel].title);
            SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
            Print(L"  Kernel:  %s\r\n", entries[sel].kernel);
            Print(L"  Initrd:  %s\r\n", entries[sel].initrd);
            Print(L"  Cmdline: %s\r\n", entries[sel].cmdline);
            PauseKey();
            DrawMenu(entries, count, sel, timeout, tick);
        } else if (k.UnicodeChar == L'c' || k.UnicodeChar == L'C') {
            Clear();
            SetColor(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
            Print(L"\r\n  Exiting NightBoot to firmware...\r\n");
            return EFI_SUCCESS;
        } else if (k.ScanCode == SCAN_ESC) {
            countdown = FALSE; tick = -1;
            DrawMenu(entries, count, sel, timeout, tick);
        }
    }

    return EFI_SUCCESS;
}
