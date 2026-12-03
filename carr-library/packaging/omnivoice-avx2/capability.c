/* Baseline-ISA observer only. Never loads OmniVoice or performs AVX arithmetic.
 * CPUID/XGETBV conditions follow the pinned LLVM compiler-rt x86 detector.
 * The same raw evidence is validated independently by the Python controller.
 */
#define WIN32_LEAN_AND_MEAN
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#elif _WIN32_WINNT < 0x0601
#error "The capability observer requires Windows 7 or newer API declarations."
#endif
#include <windows.h>
#include <cpuid.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct observation {
    unsigned bit;
    unsigned maximum;
    unsigned ecx1;
    unsigned ebx7;
    unsigned xgetbv_called;
    uint64_t xcr0;
};

static int error(const char *where) {
    fprintf(stderr, "capability observer: %s failed (Win32=%lu)\n",
            where, (unsigned long)GetLastError());
    return 1;
}

static uint64_t read_xcr0(void) {
    unsigned lo, hi;
    __asm__ volatile(".byte 0x0f, 0x01, 0xd0"
                     : "=a"(lo), "=d"(hi) : "c"(0));
    return ((uint64_t)hi << 32) | lo;
}

int main(void) {
    HANDLE process = GetCurrentProcess(), thread = GetCurrentThread();
    DWORD_PTR process_mask = 0, system_mask = 0, after_mask = 0, after_system = 0;
    GROUP_AFFINITY initial, observed, restored;
    USHORT groups[64], group_count = 64;
    struct observation rows[64];
    unsigned count = 0;
    memset(&initial, 0, sizeof(initial));
    memset(rows, 0, sizeof(rows));
    if (!GetProcessGroupAffinity(process, &group_count, groups) || group_count != 1)
        return error("single processor group");
    if (!GetProcessAffinityMask(process, &process_mask, &system_mask) ||
        !process_mask || (process_mask & ~system_mask))
        return error("process affinity");
    if (!GetThreadGroupAffinity(thread, &initial) || initial.Group != groups[0])
        return error("thread group");
    for (unsigned bit = 0; bit < 64; ++bit) {
        DWORD_PTR selected = (DWORD_PTR)1 << bit;
        if (!(process_mask & selected)) continue;
        DWORD_PTR previous = SetThreadAffinityMask(thread, selected);
        if (!previous) return error("select observed processor");
        int first_error = 0;
        PROCESSOR_NUMBER current;
        memset(&current, 0, sizeof(current));
        memset(&observed, 0, sizeof(observed));
        GetCurrentProcessorNumberEx(&current);
        if (!GetThreadGroupAffinity(thread, &observed) ||
            observed.Group != initial.Group || observed.Mask != selected ||
            current.Group != initial.Group || current.Number != bit) {
            first_error = error("actual selected processor");
        } else {
            struct observation *row = &rows[count];
            unsigned a = 0, b = 0, c = 0, d = 0;
            row->bit = bit;
            row->maximum = __get_cpuid_max(0, NULL);
            if (row->maximum >= 1) {
                __cpuid_count(1, 0, a, b, c, d);
                row->ecx1 = c;
            }
            if (row->maximum >= 7) {
                __cpuid_count(7, 0, a, b, c, d);
                row->ebx7 = b;
            }
            if ((row->ecx1 & (bit_XSAVE | bit_OSXSAVE)) ==
                (bit_XSAVE | bit_OSXSAVE)) {
                row->xgetbv_called = 1;
                row->xcr0 = read_xcr0();
            }
            (void)a; (void)b; (void)c; (void)d;
            ++count;
        }
        if (!SetThreadAffinityMask(thread, previous)) {
            error("restore selected processor");
            return 1;
        }
        if (first_error) return first_error;
    }
    memset(&restored, 0, sizeof(restored));
    if (!count || !GetProcessAffinityMask(process, &after_mask, &after_system) ||
        after_mask != process_mask || after_system != system_mask ||
        !GetThreadGroupAffinity(thread, &restored) ||
        restored.Group != initial.Group || restored.Mask != initial.Mask)
        return error("unchanged process and thread affinity");
    printf("{\"schema\":1,\"kind\":\"windows-avx2-os-state\","
           "\"pid\":%lu,\"processor_group\":%u,"
           "\"process_mask\":%llu,\"system_mask\":%llu,"
           "\"process_mask_after\":%llu,\"system_mask_after\":%llu,"
           "\"thread_mask_before\":%llu,\"thread_mask_after\":%llu,\"processors\":[",
           (unsigned long)GetCurrentProcessId(), (unsigned)initial.Group,
           (unsigned long long)process_mask, (unsigned long long)system_mask,
           (unsigned long long)after_mask, (unsigned long long)after_system,
           (unsigned long long)initial.Mask, (unsigned long long)restored.Mask);
    for (unsigned i = 0; i < count; ++i) {
        const struct observation *row = &rows[i];
        printf("%s{\"bit\":%u,\"maximum_leaf\":%u,\"leaf1_ecx\":%u,"
               "\"leaf7_ebx\":%u,\"xgetbv_called\":%s,\"xcr0\":%llu}",
               i ? "," : "", row->bit, row->maximum, row->ecx1, row->ebx7,
               row->xgetbv_called ? "true" : "false",
               (unsigned long long)row->xcr0);
    }
    puts("]}");
    return ferror(stdout) ? 1 : 0;
}
