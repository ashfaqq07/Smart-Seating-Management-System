/**
 * SmartSeat C Seating Engine (seat_engine.c)
 *
 * High-performance deterministic examination seating allocation engine.
 * Implements:
 * 1. 2D Seat Grid Matrix Representation
 * 2. Orthogonal Adjacency Conflict Verification (Bipartite Section Graph)
 * 3. Greedy Disjoint Interleaved Section Allocation
 * 4. Invariant Enforcement for Blocked Aisle/Pillar Desks
 * 5. Complete vs. Valid Partial Allocation Classification
 *
 * Compilation:
 *   gcc -O3 -std=c99 -Wall -Wextra seat_engine.c -o seat_engine
 * Windows (MSYS2 / MinGW):
 *   gcc -O3 -std=c99 -Wall -Wextra seat_engine.c -o seat_engine.exe
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>

#define MAX_STUDENTS 4096
#define MAX_ROWS 64
#define MAX_COLS 64
#define STR_LEN 128

typedef struct {
    char id[STR_LEN];
    char reg_no[STR_LEN];
    char name[STR_LEN];
    char department[STR_LEN];
    char section[STR_LEN];
    int semester;
} Student;

typedef struct {
    int row;
    int col;
    bool is_blocked;
    bool is_occupied;
    bool is_conflict;
    char conflict_reason[STR_LEN * 2];
    Student student;
} Seat;

typedef struct {
    int rows;
    int cols;
    Seat grid[MAX_ROWS][MAX_COLS];
} HallGrid;

/* Global buffers */
static Student g_students[MAX_STUDENTS];
static int g_student_count = 0;
static HallGrid g_hall;

static void safe_copy(char *dst, size_t dst_size, const char *src) {
    if (dst_size == 0) return;
    if (!src) {
        dst[0] = '\0';
        return;
    }
    snprintf(dst, dst_size, "%s", src);
}

static void print_json_escaped(const char *str) {
    putchar('"');
    if (str) {
        for (const unsigned char *p = (const unsigned char *)str; *p != '\0'; p++) {
            unsigned char ch = *p;
            switch (ch) {
                case '"':  fputs("\\\"", stdout); break;
                case '\\': fputs("\\\\", stdout); break;
                case '\b': fputs("\\b", stdout); break;
                case '\f': fputs("\\f", stdout); break;
                case '\n': fputs("\\n", stdout); break;
                case '\r': fputs("\\r", stdout); break;
                case '\t': fputs("\\t", stdout); break;
                default:
                    if (ch < 0x20) {
                        printf("\\u%04x", ch);
                    } else {
                        putchar((int)ch);
                    }
                    break;
            }
        }
    }
    putchar('"');
}

/* Split a line by delimiter without collapsing empty fields */
static int split_fields(char *line, char delim, char *fields[], int max_fields) {
    int count = 0;
    char *cursor = line;
    fields[count++] = cursor;
    while (*cursor != '\0' && count < max_fields) {
        if (*cursor == delim) {
            *cursor = '\0';
            fields[count++] = cursor + 1;
        }
        cursor++;
    }
    return count;
}

/* Comparator for sorting students by Section then Registration Number */
static int compare_students(const void *a, const void *b) {
    const Student *sa = (const Student *)a;
    const Student *sb = (const Student *)b;
    int sec_cmp = strcmp(sa->section, sb->section);
    if (sec_cmp != 0) return sec_cmp;
    return strcmp(sa->reg_no, sb->reg_no);
}

/* Check orthogonal adjacency constraints (Left, Top during row-major traversal) */
static bool has_section_conflict(int r, int c, const char *section, char *reason_buf, size_t reason_size) {
    /* Check Left neighbor */
    if (c > 1) {
        Seat *left = &g_hall.grid[r][c - 1];
        if (left->is_occupied && !left->is_blocked) {
            if (strcmp(left->student.section, section) == 0) {
                if (reason_buf && reason_size > 0) {
                    snprintf(reason_buf, reason_size,
                             "Adjacent orthogonal seat R%d-C%d occupied by same Section (%s)",
                             r, c - 1, section);
                }
                return true;
            }
        }
    }
    /* Check Top neighbor */
    if (r > 1) {
        Seat *top = &g_hall.grid[r - 1][c];
        if (top->is_occupied && !top->is_blocked) {
            if (strcmp(top->student.section, section) == 0) {
                if (reason_buf && reason_size > 0) {
                    snprintf(reason_buf, reason_size,
                             "Adjacent orthogonal seat R%d-C%d occupied by same Section (%s)",
                             r - 1, c, section);
                }
                return true;
            }
        }
    }
    return false;
}

int main(int argc, char *argv[]) {
    /* Parse arguments: <rows> <cols> [blocked_keys...] */
    if (argc < 3) {
        fprintf(stderr, "Usage: %s <rows> <cols> [blocked_keys...]\n", argv[0]);
        return 1;
    }

    int rows = atoi(argv[1]);
    int cols = atoi(argv[2]);

    if (rows <= 0 || rows >= MAX_ROWS || cols <= 0 || cols >= MAX_COLS) {
        fprintf(stderr, "Error: Invalid hall dimensions %d x %d (must be 1..%d)\n",
                rows, cols, MAX_ROWS - 1);
        return 1;
    }

    g_hall.rows = rows;
    g_hall.cols = cols;

    /* Initialize hall grid */
    for (int r = 1; r <= rows; r++) {
        for (int c = 1; c <= cols; c++) {
            g_hall.grid[r][c].row = r;
            g_hall.grid[r][c].col = c;
            g_hall.grid[r][c].is_blocked = false;
            g_hall.grid[r][c].is_occupied = false;
            g_hall.grid[r][c].is_conflict = false;
            g_hall.grid[r][c].conflict_reason[0] = '\0';
        }
    }

    /* Read blocked seats from command line */
    for (int i = 3; i < argc; i++) {
        int br = 0, bc = 0;
        if (sscanf(argv[i], "R%d-C%d", &br, &bc) == 2) {
            if (br >= 1 && br <= rows && bc >= 1 && bc <= cols) {
                g_hall.grid[br][bc].is_blocked = true;
            }
        }
    }

    /* Read students from standard input formatted as:
     * <count>\n
     * <id>\t<reg_no>\t<name>\t<department>\t<section>\t<semester>\n
     * (Also supports comma-delimited lines for manual CLI usage)
     */
    char line[1024];
    if (fgets(line, sizeof(line), stdin)) {
        int expected_count = atoi(line);
        if (expected_count < 0 || expected_count > MAX_STUDENTS) {
            fprintf(stderr, "Error: Student count %d exceeds limit %d\n", expected_count, MAX_STUDENTS);
            return 1;
        }
        int remaining = expected_count;
        while (remaining > 0 && fgets(line, sizeof(line), stdin)) {
            line[strcspn(line, "\r\n")] = '\0';
            if (strlen(line) == 0) continue;

            char delim = (strchr(line, '\t') != NULL) ? '\t' : ',';
            char *fields[8] = {0};
            int nfields = split_fields(line, delim, fields, 8);

            Student s;
            memset(&s, 0, sizeof(Student));
            safe_copy(s.id, sizeof(s.id), nfields > 0 ? fields[0] : "");
            safe_copy(s.reg_no, sizeof(s.reg_no), nfields > 1 ? fields[1] : "");
            safe_copy(s.name, sizeof(s.name), nfields > 2 ? fields[2] : "");
            safe_copy(s.department, sizeof(s.department), nfields > 3 ? fields[3] : "");
            safe_copy(s.section, sizeof(s.section), (nfields > 4 && fields[4][0] != '\0') ? fields[4] : "A");
            s.semester = (nfields > 5 && fields[5][0] != '\0') ? atoi(fields[5]) : 4;

            if (g_student_count < MAX_STUDENTS) {
                g_students[g_student_count++] = s;
            }
            remaining--;
        }
    }

    /* Sort students by section and registration number */
    qsort(g_students, (size_t)g_student_count, sizeof(Student), compare_students);

    bool allocated_mask[MAX_STUDENTS];
    memset(allocated_mask, 0, sizeof(allocated_mask));

    int allocated_count = 0;
    int conflict_count = 0;

    /* Greedy matrix placement */
    for (int r = 1; r <= rows; r++) {
        for (int c = 1; c <= cols; c++) {
            if (g_hall.grid[r][c].is_blocked) continue;

            /* Find best candidate student without orthogonal section conflict */
            int chosen_idx = -1;
            for (int i = 0; i < g_student_count; i++) {
                if (!allocated_mask[i]) {
                    if (!has_section_conflict(r, c, g_students[i].section, NULL, 0)) {
                        chosen_idx = i;
                        break;
                    }
                }
            }

            /* Fallback: if no conflict-free student exists but students remain */
            bool is_conflict = false;
            char reason[STR_LEN * 2] = {0};
            if (chosen_idx == -1) {
                for (int i = 0; i < g_student_count; i++) {
                    if (!allocated_mask[i]) {
                        chosen_idx = i;
                        is_conflict = true;
                        conflict_count++;
                        if (!has_section_conflict(r, c, g_students[i].section, reason, sizeof(reason))) {
                            snprintf(reason, sizeof(reason),
                                     "Adjacent section match for Section %s", g_students[i].section);
                        }
                        break;
                    }
                }
            }

            if (chosen_idx != -1) {
                allocated_mask[chosen_idx] = true;
                Seat *seat = &g_hall.grid[r][c];
                seat->is_occupied = true;
                seat->is_conflict = is_conflict;
                if (is_conflict) {
                    safe_copy(seat->conflict_reason, sizeof(seat->conflict_reason), reason);
                } else {
                    seat->conflict_reason[0] = '\0';
                }
                seat->student = g_students[chosen_idx];
                allocated_count++;
            }
        }
    }

    int awaiting_count = g_student_count - allocated_count;
    const char *status = (awaiting_count == 0) ? "complete" : "partial";

    /* Output formatted JSON matching GreedyAllocator schema */
    printf("{\n");
    printf("  \"status\": \"%s\",\n", status);
    printf("  \"allocated_count\": %d,\n", allocated_count);
    printf("  \"awaiting_count\": %d,\n", awaiting_count);
    printf("  \"conflict_count\": %d,\n", conflict_count);
    printf("  \"total_seats\": %d,\n", rows * cols);
    printf("  \"allocations\": [\n");

    bool first = true;
    for (int r = 1; r <= rows; r++) {
        for (int c = 1; c <= cols; c++) {
            Seat *s = &g_hall.grid[r][c];
            if (s->is_occupied) {
                if (!first) printf(",\n");
                printf("    {\"seat_id\": \"R%d-C%d\", \"row\": %d, \"col\": %d, \"student_id\": ", r, c, r, c);
                print_json_escaped(s->student.id);
                printf(", \"reg_no\": ");
                print_json_escaped(s->student.reg_no);
                printf(", \"student_name\": ");
                print_json_escaped(s->student.name);
                printf(", \"department\": ");
                print_json_escaped(s->student.department);
                printf(", \"section\": ");
                print_json_escaped(s->student.section);
                printf(", \"is_conflict\": %s, \"conflict_reason\": ", s->is_conflict ? "true" : "false");
                if (s->is_conflict && s->conflict_reason[0] != '\0') {
                    print_json_escaped(s->conflict_reason);
                } else {
                    printf("null");
                }
                printf("}");
                first = false;
            }
        }
    }

    printf("\n  ],\n");
    printf("  \"unassigned_ids\": [\n");
    first = true;
    for (int i = 0; i < g_student_count; i++) {
        if (!allocated_mask[i]) {
            if (!first) printf(",\n");
            printf("    ");
            print_json_escaped(g_students[i].id);
            first = false;
        }
    }
    printf("\n  ]\n");
    printf("}\n");

    return 0;
}
