/*
 * NightBoot - custom UEFI boot manager for Night OS
 * gnu-efi, x86_64. Branded menu, boots Linux EFI stub kernels
 * with initrd via LINUX_EFI_INITRD_MEDIA_GUID LoadFile2 protocol.
 * SPDX-License-Identifier: MIT
 */
#include <efi.h>
#include <efilib.h>

/* freestanding shims - real symbol names; weak to avoid conflicts with libefi */
__attribute__((used, weak, optimize("no-builtin-strlen","no-tree-loop-distribute-patterns"))) UINTN strlen(const char *s){ const char *p=s; while(*p) p++; return (UINTN)(p-s); }
__attribute__((used, weak, optimize("no-builtin-strcmp","no-tree-loop-distribute-patterns"))) int strcmp(const char *a,const char *b){ while(*a && (*a==*b)){ a++; b++; } return (unsigned char)*a-(unsigned char)*b; }
__attribute__((used, weak, optimize("no-builtin-memcpy","no-tree-loop-distribute-patterns"))) void *memcpy(void *d, const void *s, UINTN n){ unsigned char *p=(unsigned char*)d; const unsigned char *q=(const unsigned char*)s; for(UINTN i=0;i<n;i++) p[i]=q[i]; return d; }
__attribute__((used, weak, optimize("no-builtin-memset","no-tree-loop-distribute-patterns"))) void *memset(void *d, int c, UINTN n){ unsigned char *p=(unsigned char*)d; for(UINTN i=0;i<n;i++) p[i]=(unsigned char)c; return d; }
__attribute__((used, weak, optimize("no-builtin-memcmp","no-tree-loop-distribute-patterns"))) int memcmp(const void *a, const void *b, UINTN n){ const unsigned char *p=(const unsigned char*)a,*q=(const unsigned char*)b; for(UINTN i=0;i<n;i++){ if(p[i]!=q[i]) return (int)p[i]-(int)q[i]; } return 0; }

#ifndef CHAR_CARRIAGE_RETURN
#define CHAR_CARRIAGE_RETURN 0x000D
#endif

#ifndef EFI_LOAD_FILE2_PROTOCOL_GUID
#define EFI_LOAD_FILE2_PROTOCOL_GUID \
  { 0x4006c0c1, 0xfcb3, 0x403e, { 0x99, 0x6d, 0x4a, 0x6c, 0x87, 0x24, 0xe0, 0x6d } }
#endif

static EFI_GUID gLoadFile2Guid = EFI_LOAD_FILE2_PROTOCOL_GUID;
/* Linux EFI initrd media GUID: 5568e427-68fc-4f3d-ac74-ca555231cc68 */
static EFI_GUID gLinuxInitrdMediaGuid = { 0x5568e427, 0x68fc, 0x4f3d, { 0xac, 0x74, 0xca, 0x55, 0x52, 0x31, 0xcc, 0x68 } };
static EFI_GUID gEfiLoadedImageGuid = EFI_LOADED_IMAGE_PROTOCOL_GUID;
static EFI_GUID gEfiSimpleFsGuid = EFI_SIMPLE_FILE_SYSTEM_PROTOCOL_GUID;
static EFI_GUID gEfiDevicePathGuid = EFI_DEVICE_PATH_PROTOCOL_GUID;

typedef struct {
    CHAR16 title[128];
    CHAR16 kernel[256];
    CHAR16 initrd[256];
    CHAR16 options[512];
} ENTRY;

typedef struct {
    EFI_LOAD_FILE_PROTOCOL lf2;
    VOID  *base;
    UINTN  size;
} INITRD_CTX;

static INITRD_CTX *gInitrd = NULL;

static void C(CHAR16 *s) {
    UINTN cols = 0, rows = 0;
    uefi_call_wrapper(ST->ConOut->QueryMode, 4, ST->ConOut, ST->ConOut->Mode->Mode, &cols, &rows);
    UINTN len = StrLen(s);
    UINTN pad = (cols > len) ? (cols - len) / 2 : 0;
    for (UINTN i = 0; i < pad; i++) Print(L" ");
    Print(L"%s", s);
}

static void Banner(void) {
    uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut);
    uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\n");
    C(L" _   _ _       _     _      ___  ____  \n");
    C(L"| \\ | (_) __ _| |__ | |_   / _ \\/ ___| \n");
    C(L"|  \\| | |/ _` | '_ \\| __| | | | \\___ \\ \n");
    C(L"| |\\  | | (_| | | | | |_  | |_| |___) |\n");
    C(L"|_| \\_|_|\\__, |_| |_|\\__|  \\___/|____/ \n");
    C(L"         |___/                         \n");
    Print(L"\n");
    uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, EFI_WHITE | EFI_BACKGROUND_BLACK);
    C(L"Night OS  -  custom boot manager\n");
    C(L"Arch base  |  niri  |  KDE Plasma  |  Night Store\n");
    Print(L"\n");
    uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, EFI_DARKGRAY | EFI_BACKGROUND_BLACK);
    C(L"----------------------------------------------------------\n");
    Print(L"\n");
}

static void SetAttr(UINTN a) {
    uefi_call_wrapper(ST->ConOut->SetAttribute, 2, ST->ConOut, a);
}

static void WaitKey(void) {
    Print(L"\n  Press any key...");
    UINTN idx = 0;
    uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
    EFI_INPUT_KEY k; uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k);
    Print(L"\n");
}

static EFI_FILE_PROTOCOL *OpenRoot(EFI_HANDLE ImageHandle) {
    EFI_LOADED_IMAGE_PROTOCOL *loaded = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->HandleProtocol, 3, ImageHandle, &gEfiLoadedImageGuid, (VOID**)&loaded);
    if (EFI_ERROR(st)) return NULL;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs = NULL;
    st = uefi_call_wrapper(BS->HandleProtocol, 3, loaded->DeviceHandle, &gEfiSimpleFsGuid, (VOID**)&fs);
    if (EFI_ERROR(st)) return NULL;
    EFI_FILE_PROTOCOL *root = NULL;
    st = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root);
    if (EFI_ERROR(st)) return NULL;
    return root;
}

static EFI_STATUS ReadFile(EFI_FILE_PROTOCOL *root, CHAR16 *path, VOID **buf, UINTN *size) {
    EFI_FILE_PROTOCOL *fh = NULL;
    EFI_STATUS st = uefi_call_wrapper(root->Open, 5, root, &fh, path, EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(st)) return st;
    EFI_FILE_INFO *info = NULL;
    UINTN infoSz = 0;
    st = uefi_call_wrapper(fh->GetInfo, 4, fh, &gEfiFileInfoGuid, &infoSz, NULL);
    if (st != EFI_BUFFER_TOO_SMALL) { uefi_call_wrapper(fh->Close, 1, fh); return st; }
    info = AllocatePool(infoSz);
    if (!info) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_OUT_OF_RESOURCES; }
    st = uefi_call_wrapper(fh->GetInfo, 4, fh, &gEfiFileInfoGuid, &infoSz, info);
    if (EFI_ERROR(st)) { FreePool(info); uefi_call_wrapper(fh->Close, 1, fh); return st; }
    UINTN fsz = (UINTN)info->FileSize;
    FreePool(info);
    VOID *data = AllocatePool(fsz + 2);
    if (!data) { uefi_call_wrapper(fh->Close, 1, fh); return EFI_OUT_OF_RESOURCES; }
    st = uefi_call_wrapper(fh->Read, 3, fh, &fsz, data);
    uefi_call_wrapper(fh->Close, 1, fh);
    if (EFI_ERROR(st)) { FreePool(data); return st; }
    ((CHAR8*)data)[fsz] = 0;
    ((CHAR8*)data)[fsz+1] = 0;
    *buf = data; *size = fsz;
    return EFI_SUCCESS;
}

static void AsciiToUtf16(const char *a, CHAR16 *u, UINTN maxChars) {
    UINTN i = 0;
    while (a[i] && i + 1 < maxChars) { u[i] = (CHAR16)(unsigned char)a[i]; i++; }
    u[i] = 0;
}

static void Trim(char *s) {
    /* trim leading */
    char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\r') p++;
    if (p != s) {
        char *d = s;
        while (*p) *d++ = *p++;
        *d = 0;
    }
    /* trim trailing */
    UINTN n = 0; while (s[n]) n++;
    while (n > 0 && (s[n-1] == ' ' || s[n-1] == '\t' || s[n-1] == '\r' || s[n-1] == '\n')) { s[n-1] = 0; n--; }
}

static INTN ParseConfig(char *buf, UINTN sz, ENTRY *entries, INTN maxE) {
    INTN count = 0;
    ENTRY *cur = NULL;
    char *p = buf;
    char *end = buf + sz;
    char line[1024];
    while (p < end && count < maxE) {
        UINTN li = 0;
        while (p < end && *p != '\n' && *p != '\r' && li + 1 < sizeof(line)) line[li++] = *p++;
        line[li] = 0;
        while (p < end && (*p == '\n' || *p == '\r')) p++;
        Trim(line);
        if (line[0] == 0 || line[0] == '#') continue;
        if (strncmpa((CHAR8*)line, (CHAR8*)"entry ", 6) == 0) {
            cur = &entries[count];
            SetMem(cur, sizeof(ENTRY), 0);
            AsciiToUtf16(line + 6, cur->title, 128);
            count++;
        } else if (strncmpa((CHAR8*)line, (CHAR8*)"linux ", 6) == 0) {
            if (cur) AsciiToUtf16(line + 6, cur->kernel, 256);
        } else if (strncmpa((CHAR8*)line, (CHAR8*)"initrd ", 7) == 0) {
            if (cur) AsciiToUtf16(line + 7, cur->initrd, 256);
        } else if (strncmpa((CHAR8*)line, (CHAR8*)"options ", 8) == 0) {
            if (cur) AsciiToUtf16(line + 8, cur->options, 512);
        }
    }
    return count;
}

static void DefaultEntries(ENTRY *entries, INTN *count) {
    *count = 2;
    SetMem(&entries[0], sizeof(ENTRY), 0);
    StrCpy(entries[0].title,  L"Night OS (Live, niri + KDE)");
    StrCpy(entries[0].kernel, L"\\arch\\boot\\x86_64\\vmlinuz-linux");
    StrCpy(entries[0].initrd, L"\\arch\\boot\\x86_64\\initramfs-linux.img");
    StrCpy(entries[0].options, L"archisobasedir=arch archisosearchuuid= archisolabel=NIGHTOS cow_spacesize=4G copytoram=n");

    SetMem(&entries[1], sizeof(ENTRY), 0);
    StrCpy(entries[1].title,  L"Night OS (Safe graphics / nomodeset)");
    StrCpy(entries[1].kernel, L"\\arch\\boot\\x86_64\\vmlinuz-linux");
    StrCpy(entries[1].initrd, L"\\arch\\boot\\x86_64\\initramfs-linux.img");
    StrCpy(entries[1].options, L"archisobasedir=arch archisosearchuuid= archisolabel=NIGHTOS cow_spacesize=4G copytoram=n nomodeset nouveau.modeset=0 i915.modeset=1");
}

/* ---------- initrd LoadFile2 protocol ---------- */
static EFI_STATUS EFIAPI InitrdLoadFile2(
    EFI_LOAD_FILE_PROTOCOL *This,
    EFI_DEVICE_PATH_PROTOCOL *FilePath,
    BOOLEAN BootPolicy,
    UINTN *BufferSize,
    VOID *Buffer
) {
    (void)This; (void)FilePath; (void)BootPolicy;
    if (!gInitrd) return EFI_NOT_FOUND;
    if (!BufferSize) return EFI_INVALID_PARAMETER;
    if (Buffer == NULL || *BufferSize < gInitrd->size) {
        *BufferSize = gInitrd->size;
        return EFI_BUFFER_TOO_SMALL;
    }
    CopyMem(Buffer, gInitrd->base, gInitrd->size);
    *BufferSize = gInitrd->size;
    return EFI_SUCCESS;
}

static EFI_STATUS InstallInitrd(VOID *data, UINTN size, EFI_HANDLE *outHandle) {
    gInitrd = AllocatePool(sizeof(INITRD_CTX));
    if (!gInitrd) return EFI_OUT_OF_RESOURCES;
    gInitrd->base = data;
    gInitrd->size = size;
    gInitrd->lf2.LoadFile = InitrdLoadFile2;

    struct {
        VENDOR_DEVICE_PATH vendor;
        EFI_DEVICE_PATH_PROTOCOL end;
    } dp;
    SetMem(&dp, sizeof(dp), 0);
    dp.vendor.Header.Type = MEDIA_DEVICE_PATH;
    dp.vendor.Header.SubType = MEDIA_VENDOR_DP;
    dp.vendor.Header.Length[0] = sizeof(VENDOR_DEVICE_PATH) & 0xFF;
    dp.vendor.Header.Length[1] = (sizeof(VENDOR_DEVICE_PATH) >> 8) & 0xFF;
    CopyMem(&dp.vendor.Guid, &gLinuxInitrdMediaGuid, sizeof(EFI_GUID));
    dp.end.Type = END_DEVICE_PATH_TYPE;
    dp.end.SubType = END_ENTIRE_DEVICE_PATH_SUBTYPE;
    dp.end.Length[0] = sizeof(EFI_DEVICE_PATH_PROTOCOL) & 0xFF;
    dp.end.Length[1] = 0;

    EFI_HANDLE h = NULL;
    EFI_STATUS st = uefi_call_wrapper(BS->InstallMultipleProtocolInterfaces, 6,
        &h,
        &gEfiDevicePathGuid, &dp,
        &gLoadFile2Guid, &gInitrd->lf2,
        NULL);
    if (EFI_ERROR(st)) return st;
    *outHandle = h;
    return EFI_SUCCESS;
}

/* ---------- boot ---------- */
static EFI_STATUS BootEntry(EFI_HANDLE ImageHandle, EFI_FILE_PROTOCOL *root, ENTRY *e) {
    SetAttr(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"\n  NightBoot: booting '%s'\n\n", e->title);
    SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);

    Print(L"  [1/3] kernel : %s\n", e->kernel);
    VOID *kbuf = NULL; UINTN ksz = 0;
    EFI_STATUS st = ReadFile(root, e->kernel, &kbuf, &ksz);
    if (EFI_ERROR(st)) {
        Print(L"  ERROR: kernel not found (%r)\n", st);
        WaitKey();
        return st;
    }
    Print(L"         %u bytes\n", (unsigned)ksz);

    VOID *ibuf = NULL; UINTN isz = 0;
    if (e->initrd[0]) {
        Print(L"  [2/3] initrd : %s\n", e->initrd);
        st = ReadFile(root, e->initrd, &ibuf, &isz);
        if (EFI_ERROR(st)) {
            Print(L"  WARN: initrd not found (%r), continuing without initrd\n", st);
            ibuf = NULL; isz = 0;
        } else {
            Print(L"         %u bytes\n", (unsigned)isz);
        }
    } else {
        Print(L"  [2/3] initrd : (none)\n");
    }

    Print(L"  [3/3] starting kernel...\n");

    EFI_HANDLE initrdHandle = NULL;
    if (ibuf && isz > 0) {
        st = InstallInitrd(ibuf, isz, &initrdHandle);
        if (EFI_ERROR(st)) {
            Print(L"  WARN: initrd protocol install failed (%r)\n", st);
            initrdHandle = NULL;
        } else {
            Print(L"         initrd registered (LINUX_EFI_INITRD_MEDIA_GUID)\n");
        }
    }

    EFI_HANDLE kernelImage = NULL;
    st = uefi_call_wrapper(BS->LoadImage, 6, FALSE, ImageHandle, NULL, kbuf, ksz, &kernelImage);
    if (EFI_ERROR(st)) {
        Print(L"  ERROR: LoadImage failed (%r)\n", st);
        if (initrdHandle) uefi_call_wrapper(BS->UninstallMultipleProtocolInterfaces, 4,
            initrdHandle, &gEfiDevicePathGuid, NULL, &gLoadFile2Guid, NULL, NULL);
        WaitKey();
        return st;
    }

    /* set cmdline as LoadOptions */
    EFI_LOADED_IMAGE_PROTOCOL *li = NULL;
    st = uefi_call_wrapper(BS->HandleProtocol, 3, kernelImage, &gEfiLoadedImageGuid, (VOID**)&li);
    if (!EFI_ERROR(st) && li) {
        UINTN chars = StrLen(e->options) + 1;
        UINTN bytes = chars * sizeof(CHAR16);
        CHAR16 *cmd = AllocatePool(bytes);
        if (cmd) {
            CopyMem(cmd, e->options, bytes);
            li->LoadOptions = cmd;
            li->LoadOptionsSize = (UINT32)bytes;
        }
    }

    st = uefi_call_wrapper(BS->StartImage, 3, kernelImage, NULL, NULL);
    Print(L"\n  Kernel returned: %r\n", st);
    WaitKey();
    return st;
}

/* ---------- menu ---------- */
static void DrawMenu(ENTRY *entries, INTN count, INTN sel, INTN timeoutSec) {
    Banner();
    SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  Select boot entry:\n\n");
    for (INTN i = 0; i < count; i++) {
        if (i == sel) {
            SetAttr(EFI_BLACK | EFI_BACKGROUND_LIGHTGRAY);
            Print(L"  > %-60s \n", entries[i].title);
        } else {
            SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
            Print(L"    %-60s \n", entries[i].title);
        }
    }
    SetAttr(EFI_DARKGRAY | EFI_BACKGROUND_BLACK);
    Print(L"\n  Up/Down: select   Enter: boot   e: edit cmdline   c: EFI shell/firmware\n");
    if (timeoutSec >= 0) {
        SetAttr(EFI_YELLOW | EFI_BACKGROUND_BLACK);
        Print(L"  Auto-boot in %d s (press any key to stop timer)   \n", timeoutSec);
    } else {
        Print(L"  Timer stopped.                                \n");
    }
    SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
}

static void EditCmdline(ENTRY *e) {
    Banner();
    SetAttr(EFI_LIGHTCYAN | EFI_BACKGROUND_BLACK);
    Print(L"  Edit kernel options for: %s\n\n", e->title);
    SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
    Print(L"  Current:\n  %s\n\n", e->options);
    Print(L"  Type new options and press Enter (blank = keep current):\n  > ");

    CHAR16 buf[512];
    UINTN len = 0;
    buf[0] = 0;
    for (;;) {
        UINTN idx = 0;
        uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
        EFI_INPUT_KEY k;
        if (EFI_ERROR(uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k))) continue;
        if (k.UnicodeChar == CHAR_CARRIAGE_RETURN) { Print(L"\n"); break; }
        if (k.UnicodeChar == 8 || k.UnicodeChar == 127) {
            if (len > 0) { len--; buf[len] = 0; Print(L"\b \b"); }
            continue;
        }
        if (k.UnicodeChar >= 32 && k.UnicodeChar < 127 && len + 1 < 512) {
            buf[len++] = k.UnicodeChar;
            buf[len] = 0;
            CHAR16 tmp[2]; tmp[0] = k.UnicodeChar; tmp[1] = 0;
            Print(L"%s", tmp);
        }
    }
    if (len > 0) {
        CopyMem(e->options, buf, (len + 1) * sizeof(CHAR16));
    }
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable) {
    InitializeLib(ImageHandle, SystemTable);

    /* try to set a nice console mode */
    uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut);

    ENTRY entries[8];
    INTN count = 0;
    SetMem(entries, sizeof(entries), 0);

    /* load config from ESP root */
    EFI_FILE_PROTOCOL *root = OpenRoot(ImageHandle);
    if (root) {
        VOID *cfg = NULL; UINTN cfgSz = 0;
        EFI_STATUS st = ReadFile(root, L"\\EFI\\nightos\\boot.cfg", &cfg, &cfgSz);
        if (EFI_ERROR(st)) {
            st = ReadFile(root, L"\\boot.cfg", &cfg, &cfgSz);
        }
        if (!EFI_ERROR(st) && cfg) {
            count = ParseConfig((char*)cfg, cfgSz, entries, 8);
            FreePool(cfg);
        }
    }

    if (count == 0) {
        DefaultEntries(entries, &count);
    }

    INTN sel = 0;
    INTN timeout = 10; /* seconds */
    BOOLEAN timerActive = TRUE;

    for (;;) {
        DrawMenu(entries, count, sel, timeout);

        /* wait 1 second for a key, or tick */
        EFI_INPUT_KEY k;
        SetMem(&k, sizeof(k), 0);
        BOOLEAN gotKey = FALSE;

        if (timerActive && timeout >= 0) {
            /* poll: wait for key event with 1s stall loop */
            UINTN idx = 0;
            EFI_STATUS ws = uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
            /* we can't do a 1-second timed wait easily without a timer event; 
               so use Stall in small chunks and CheckEvent */
            (void)ws;
            /* simpler: just use WaitForEvent (blocking) but first show timeout */
            /* fallback to blocking read with manual timer via Stall+ReadKeyStroke polling */
        }

        /* Polling loop: 1 second total, 100ms steps */
        {
            BOOLEAN keyPressed = FALSE;
            for (int tick = 0; tick < 10; tick++) {
                /* check for key */
                EFI_STATUS ks = uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k);
                if (!EFI_ERROR(ks)) { keyPressed = TRUE; gotKey = TRUE; break; }
                uefi_call_wrapper(BS->Stall, 1, 100000); /* 100ms */
            }
            if (!keyPressed && timerActive) {
                if (timeout > 0) {
                    timeout--;
                    if (timeout == 0) {
                        /* auto boot */
                        BootEntry(ImageHandle, root, &entries[sel]);
                        /* if boot returned, reset timer */
                        timeout = -1;
                        timerActive = FALSE;
                    }
                }
                continue;
            }
            if (!keyPressed) {
                /* timer not active, block on key */
                UINTN idx = 0;
                uefi_call_wrapper(BS->WaitForEvent, 3, 1, &ST->ConIn->WaitForKey, &idx);
                if (EFI_ERROR(uefi_call_wrapper(ST->ConIn->ReadKeyStroke, 2, ST->ConIn, &k))) continue;
                gotKey = TRUE;
            }
        }

        if (!gotKey) continue;
        /* any key stops timer */
        timerActive = FALSE;
        timeout = -1;

        if (k.ScanCode == 0x01) { /* Up */
            if (sel > 0) sel--;
        } else if (k.ScanCode == 0x02) { /* Down */
            if (sel + 1 < count) sel++;
        } else if (k.UnicodeChar == CHAR_CARRIAGE_RETURN || k.UnicodeChar == '\n') {
            BootEntry(ImageHandle, root, &entries[sel]);
        } else if (k.UnicodeChar == L'e' || k.UnicodeChar == L'E') {
            EditCmdline(&entries[sel]);
        } else if (k.UnicodeChar == L'c' || k.UnicodeChar == L'C') {
            /* exit to firmware/next boot option */
            SetAttr(EFI_LIGHTGRAY | EFI_BACKGROUND_BLACK);
            Print(L"\n  Exiting NightBoot to firmware...\n");
            uefi_call_wrapper(BS->Stall, 1, 500000);
            return EFI_SUCCESS;
        }
        /* other keys: just redraw */
    }

    return EFI_SUCCESS;
}
