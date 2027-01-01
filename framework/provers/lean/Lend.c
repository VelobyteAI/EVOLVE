/* A process that has loaded what a package rests on lends a copy of itself to each one who asks, and stays as it is.
 * The copy gets processes, files and a network of its own, so it neither finds nor leaves anything, and it ends when the one who asked is gone.
 * Once a file that was loaded is no longer what it was, the process ends and answers nobody.
 * With ASKS this is the other side: the program that opens the place where one can ask, asks there, and cuts an answer into its parts.
 * What the system declares stands here, since the compiler that Lean brings has no headers of it. */
#include <stddef.h>
#include <stdint.h>
#ifndef ASKS
#include <lean/lean.h>
#endif

typedef long ssize;
struct part { void *base; size_t size; };
struct message { void *name; unsigned name_size; struct part *parts; size_t part_count; void *control; size_t control_size; int flags; };
struct passed { size_t size; int level, type; int files[3]; };
struct place { unsigned short family; char path[108]; };
struct watched { int file; short wanted, found; };

int accept(int, void *, unsigned *), bind(int, const void *, unsigned), capset(void *, const void *), chdir(const char *), chmod(const char *, unsigned), close(int),
    connect(int, const void *, unsigned), dup2(int, int), execvp(const char *, char *const *), fchdir(int), fcntl(int, int, ...), fork(void), clock_gettime(int, long *), getgid(void), getpid(void), getuid(void),
    kill(int, int), listen(int, int), mkdir(const char *, unsigned), mount(const char *, const char *, const char *, unsigned long, const void *), open(const char *, int, ...),
    poll(struct watched *, unsigned long, int), prctl(int, ...), setrlimit(int, const unsigned long *), snprintf(char *, size_t, const char *, ...), socket(int, int, int), unlink(const char *), waitpid(int, int *, int);
ssize read(int, void *, size_t), write(int, const void *, size_t), lseek(int, ssize, int), recvmsg(int, struct message *, int), sendmsg(int, const struct message *, int);
long syscall(long, ...), strtol(const char *, char **, int);
size_t strlen(const char *);
int memcmp(const void *, const void *, size_t), strcmp(const char *, const char *);
void *memcpy(void *, const void *, size_t), *malloc(size_t);
char *strchr(const char *, int), *strrchr(const char *, int);
void _exit(int) __attribute__((noreturn));

enum { ONLY_READ = 0, ONLY_WRITE = 1, MAKE = 0100, ANEW = 01000, CLOSED_ON_EXEC = 02000000, LOCAL = 1, STREAM = 1, FILES = 1, QUIET = 0x4000, KILL = 9, SOMETHING = 1, FIRST_OF_ITS_WORLD = 1 };
enum { LONGEST_PATH = 512, PIECE = 65536, NOBODY_ANSWERED = 1, NO_ROOM = 75 };
enum { COPIED_ABOVE = 0, FLAGS_OF = 1, OUR_FILES = 100 };

/* While a copy works, its first process says so about once a second. Who hears nothing for PATIENCE_MS stops waiting, and what was asked is done without a copy. */
enum { STILL_AT_WORK = -1, PATIENCE_MS = 30000 };

static int all_written(int file, const char *from, size_t size) {
  while (size) {
    ssize done = write(file, from, size);
    if (done <= 0) return 0;
    from += done, size -= done;
  }
  return 1;
}

static int all_read(int file, void *into, size_t size) {
  for (char *at = into; size;) {
    ssize got = read(file, at, size);
    if (got <= 0) return 0;
    at += got, size -= got;
  }
  return 1;
}

#ifndef ASKS

void lean_finalize_task_manager(void);
void lean_init_task_manager(void);

enum { NEW_FILES = 0x00020000, NEW_NAME = 0x04000000, NEW_IPC = 0x08000000, NEW_USER = 0x10000000, NEW_PROCESSES = 0x20000000, NEW_NETWORK = 0x40000000, CHILD_ENDED = 17 };
enum { CLONE_CALL =
#ifdef __aarch64__
  220,
#else
  56,
#endif
  LOOK_CALL =
#ifdef __aarch64__
  291,
#else
  332,
#endif
  WATCH_PROCESS_CALL = 434, CLOSE_RANGE_CALL = 436 };
enum { NO_SETUID = 2, NO_DEVICES = 4, NO_PROGRAMS = 8, KEPT_APART = 0x4000 | (1 << 18) };
enum { DIE_WITH_PARENT = 1, NO_NEW_RIGHTS = 38, FIRST_OTHER_FILE = 5, NOT_WAITING = 1, ALL_OTHERS = -1, SIZE_OF_A_FILE = 1, FROM_HERE = -100, ALL_ABOUT_IT = 0x7ff, LOOK_AROUND_MS = 1000 };

static void must(int holds) {
  if (!holds) _exit(NOBODY_ANSWERED);
}

/* What the system says of a file: its number, its size, and when it was written and changed. */
struct look { unsigned some[8]; uint64_t number, size, others[4]; struct { int64_t s; unsigned ns; int unused; } made, changed, written; unsigned more[32]; };
struct seen { const char *path; uint64_t number, size; int64_t changed_s, written_s; unsigned changed_ns, written_ns, disk[2]; };

static long began[2];
__attribute__((constructor)) static void begin(void) { clock_gettime(0, began); }

/* A file that is not there has no number. */
static void see(const char *path, struct seen *seen) {
  static struct look look;
  *seen = (struct seen){ .path = path };
  if (!syscall(LOOK_CALL, FROM_HERE, path, 0, ALL_ABOUT_IT, &look)) *seen = (struct seen){ path, look.number, look.size, look.changed.s, look.written.s, look.changed.ns, look.written.ns, { look.more[2], look.more[3] } };
}

static int is_module(const char *path) {
  const char ends[] = ".olean";
  size_t size = strlen(path), last = sizeof ends - 1;
  return size > last && !memcmp(path + size - last, ends, last);
}

/* A file that changed while it was loaded could be any of two, so all have to be older than this process. */
static struct seen *seen_all(lean_object *paths, size_t count) {
  struct seen *all = malloc((count + 1) * sizeof *all);
  must(!!all);
  for (size_t one = 0; one < count; one++) {
    see(lean_string_cstr(lean_array_get_core(paths, one)), all + one);
    must((all[one].number || !is_module(all[one].path)) && all[one].changed_s < began[0] - 1);
  }
  return all;
}

static int are_same(const struct seen *all, size_t count) {
  for (size_t one = 0; one < count; one++) {
    struct seen now;
    const struct seen *was = all + one;
    see(was->path, &now);
    if (now.number != was->number || now.size != was->size || now.changed_s != was->changed_s || now.changed_ns != was->changed_ns
        || now.written_s != was->written_s || now.written_ns != was->written_ns || now.disk[0] != was->disk[0] || now.disk[1] != was->disk[1]) return 0;
  }
  return 1;
}

static int put(const char *file, const char *text) {
  int at = open(file, ONLY_WRITE);
  return at >= 0 && all_written(at, text, strlen(text)) && !close(at);
}

/* Reads what was sent, piece by piece. */
struct reader { int from; size_t at, size; char held[PIECE]; };

static int next(struct reader *reader) {
  if (reader->at == reader->size) {
    ssize got = read(reader->from, reader->held, PIECE);
    if (got <= 0) return -1;
    reader->at = 0, reader->size = got;
  }
  return (unsigned char)reader->held[reader->at++];
}

static void make_above(char *path) {
  for (char *end = path; (end = strchr(end, '/')); end++) *end = 0, mkdir(path, 0700), *end = '/';
}

/* Each file comes as its size and its path in a line, and its bytes. A line with nothing ends them. */
static void unpack(struct reader *reader) {
  char line[LONGEST_PATH];
  for (;;) {
    size_t count = 0;
    for (int c; (c = next(reader)) != '\n';) must(c >= 0 && count + 1 < LONGEST_PATH), line[count++] = c;
    if (!count) return;
    line[count] = 0;
    char *path;
    long left = strtol(line, &path, 10);
    must(left >= 0 && *path++ == ' ');
    make_above(path);
    int file = open(path, ONLY_WRITE | MAKE | ANEW, 0600);
    must(file >= 0);
    while (left) {
      if (reader->at == reader->size) must(next(reader) >= 0), reader->at--;
      size_t size = reader->size - reader->at;
      if (size > (size_t)left) size = left;
      must(all_written(file, reader->held + reader->at, size));
      reader->at += size, left -= size;
    }
    must(!close(file));
  }
}

static void live_apart(int user, int group) {
  char line[64];
  must(put("/proc/self/setgroups", "deny"));
  snprintf(line, sizeof line, "%d %d 1", user, user);
  must(put("/proc/self/uid_map", line));
  snprintf(line, sizeof line, "%d %d 1", group, group);
  must(put("/proc/self/gid_map", line));
  must(!mount("none", "/", 0, KEPT_APART, 0));
  must(!mount("proc", "/proc", "proc", NO_SETUID | NO_DEVICES | NO_PROGRAMS, 0));
  must(!mount("tmpfs", "/tmp", "tmpfs", NO_SETUID | NO_DEVICES, 0));
  must(!mount("tmpfs", "/dev/shm", "tmpfs", NO_SETUID | NO_DEVICES, 0));
  must(!mount("tmpfs", "/dev/pts", "tmpfs", NO_SETUID | NO_DEVICES, 0));
  must(!mkdir("/tmp/asked", 0700) && !chdir("/tmp/asked"));
}

static void give_up_rights(void) {
  unsigned version[2] = { 0x20080522, 0 }, none[6] = { 0 };
  must(!prctl(NO_NEW_RIGHTS, 1L, 0L, 0L, 0L) && !capset(version, none));
}

/* How much processor time a process took, in ticks. */
static long worked(int process) {
  char place[32], said[512];
  snprintf(place, sizeof place, "/proc/%d/stat", process);
  int file = open(place, ONLY_READ);
  ssize size = file < 0 ? 0 : read(file, said, sizeof said - 1);
  close(file);
  said[size > 0 ? size : 0] = 0;
  char *at = strrchr(said, ')');
  for (int field = 2; at && field < 14; field++) at = strchr(at + 1, ' ');
  if (!at) return 0;
  long own = strtol(at, &at, 10);
  return own + strtol(at, 0, 10);
}

/* The first process of the copy's own world. All in it ends with this one, and it ends when the one who asked is gone.
 * It says how the copy ended once nothing is left that could still write. */
static void keep(int asked, int copy) {
  struct watched both[2] = { { asked, SOMETHING, 0 }, { syscall(WATCH_PROCESS_CALL, copy, 0), SOMETHING, 0 } };
  int status, ended, sign = STILL_AT_WORK;
  must(both[1].file >= 0);
  for (long before = -1, now; !both[1].found;) {
    int found = poll(both, 2, LOOK_AROUND_MS);
    must(found >= 0 && !both[0].found);
    if (found || (now = worked(copy)) <= before) continue;
    must(all_written(asked, (char *)&sign, sizeof sign));
    before = now;
  }
  must(waitpid(copy, &status, 0) == copy);
  ended = status & 127 ? 128 + (status & 127) : status >> 8 & 255;
  must(getpid() == FIRST_OF_ITS_WORLD);
  kill(ALL_OTHERS, KILL);
  while (waitpid(ALL_OTHERS, 0, 0) > 0) {}
  all_written(asked, (char *)&ended, sizeof ended);
  _exit(0);
}

/* Returns in the copy only, which then stands where the files lie that came with the question. */
static void answer(int asked, int user, int group) {
  static struct reader reader;
  struct passed passed;
  unsigned long at_most[2];
  struct part part = { at_most, sizeof at_most };
  struct message message = { 0, 0, &part, 1, &passed, sizeof passed, 0 };
  must(getpid() == FIRST_OF_ITS_WORLD);
  must(recvmsg(asked, &message, 0) == sizeof at_most && message.control_size >= offsetof(struct passed, files) + sizeof passed.files && passed.type == FILES);
  must(!setrlimit(SIZE_OF_A_FILE, at_most));
  live_apart(user, group);
  reader.from = asked;
  unpack(&reader);
  int copy = fork();
  must(copy >= 0);
  if (copy) {
    for (int one = 0; one < 3; one++) close(passed.files[one]);
    keep(asked, copy);
  }
  must(!prctl(DIE_WITH_PARENT, (long)KILL, 0L, 0L, 0L));
  int files[3], numbers[3] = { 1, 2, 4 };
  for (int one = 0; one < 3; one++) must((files[one] = fcntl(passed.files[one], COPIED_ABOVE, OUR_FILES)) >= 0);
  for (int one = 0; one < 3; one++) must(dup2(files[one], numbers[one]) >= 0);
  int nothing = open("/dev/null", ONLY_READ);
  must(nothing >= 0 && dup2(nothing, 0) == 0 && (close(3), 1));
  must(!syscall(CLOSE_RANGE_CALL, FIRST_OTHER_FILE, ~0U, 0));
  give_up_rights();
}

lean_obj_res evolve_lend(uint32_t at, uint32_t idle_ms, b_lean_obj_arg paths, lean_obj_arg world) {
  int user = getuid(), group = getgid();
  size_t count = lean_array_size(paths);
  struct seen *all = seen_all(paths, count);
  lean_finalize_task_manager();
  for (uint64_t quiet_ms = 0;;) {
    struct watched asking = { at, SOMETHING, 0 };
    int left, found = poll(&asking, 1, LOOK_AROUND_MS);
    while ((left = waitpid(ALL_OTHERS, 0, NOT_WAITING)) > 0) {}
    must(found >= 0);
    if (!found) {
      quiet_ms = left ? quiet_ms + LOOK_AROUND_MS : 0;
      if (idle_ms && quiet_ms >= idle_ms) _exit(0);
      continue;
    }
    quiet_ms = 0;
    int asked = accept(at, 0, 0);
    must(asked >= 0);
    if (!are_same(all, count)) _exit(NOBODY_ANSWERED);
    long copy = syscall(CLONE_CALL, NEW_USER | NEW_FILES | NEW_PROCESSES | NEW_IPC | NEW_NETWORK | NEW_NAME | CHILD_ENDED, 0, 0, 0, 0);
    if (!copy) {
      close(at);
      answer(asked, user, group);
      lean_init_task_manager();
      return lean_io_result_mk_ok(lean_box(0));
    }
    close(asked);
  }
}

/* Ends the process at once. An ordinary end waits for whoever uses an open file, and so for a thread that reads what never comes. */
lean_obj_res evolve_end(uint8_t status, lean_obj_arg world) {
  _exit(status);
}

#else

static int placed(const char *folder, struct place *place) {
  const char name[] = "asks";
  place->family = LOCAL;
  memcpy(place->path, name, sizeof name);
  return chdir(folder) ? -1 : socket(LOCAL, STREAM, 0);
}

/* open FOLDER NUMBER COMMAND...: the command begins with that place open under that number. */
static int opened(char **words) {
  struct place place;
  int at = placed(words[0], &place), number = strtol(words[1], 0, 10);
  if (at < 0 || bind(at, &place, sizeof place) || chmod(place.path, 0600) || listen(at, 64)) return NOBODY_ANSWERED;
  if (at != number && (dup2(at, number) < 0 || close(at))) return NOBODY_ANSWERED;
  execvp(words[2], words + 2);
  return NOBODY_ANSWERED;
}

static int copied(int from, int to, long size) {
  static char held[PIECE];
  for (ssize got; size; size -= got)
    if ((got = read(from, held, size < PIECE ? size : PIECE)) <= 0 || !all_written(to, held, got)) return 0;
  return 1;
}

static int sent(int to, const char *name, const char *path) {
  char line[LONGEST_PATH + 32];
  int file = open(path, ONLY_READ);
  ssize size = file < 0 ? -1 : lseek(file, 0, 2);
  if (size < 0 || lseek(file, 0, 0)) return 0;
  int count = snprintf(line, sizeof line, "%ld %s\n", size, name);
  return count < LONGEST_PATH && all_written(to, line, count) && copied(file, to, size) && !close(file);
}

/* ask FOLDER BYTES (NAME FILE)...: sends these files under these names to what waits in FOLDER, with the outputs of this process, none of which may grow past BYTES,
 * and says on 3 how that ended. */
static int asked(int count, char **words) {
  struct place place;
  int answers = fcntl(4, FLAGS_OF) < 0 ? 1 : 4, from = open(".", ONLY_READ), ended, opened = placed(words[0], &place), at = fcntl(opened, COPIED_ABOVE, OUR_FILES);
  if (from < 0 || at < 0 || connect(at, &place, sizeof place) || fchdir(from) || close(from) || close(opened)) return NOBODY_ANSWERED;
  struct passed passed = { offsetof(struct passed, files) + sizeof passed.files, 1, FILES, { 1, 2, answers } };
  unsigned long bytes = strtol(words[1], 0, 10), at_most[2] = { bytes, bytes };
  struct part part = { at_most, sizeof at_most };
  struct message message = { 0, 0, &part, 1, &passed, sizeof passed, 0 };
  if (sendmsg(at, &message, QUIET) != sizeof at_most) return NOBODY_ANSWERED;
  for (int one = 2; one + 1 < count; one += 2)
    if (!sent(at, words[one], words[one + 1])) return NOBODY_ANSWERED;
  if (!all_written(at, "\n", 1)) return NOBODY_ANSWERED;
  do {
    struct watched answered = { at, SOMETHING, 0 };
    if (poll(&answered, 1, PATIENCE_MS) <= 0 || !all_read(at, &ended, sizeof ended)) return NOBODY_ANSWERED;
  } while (ended == STILL_AT_WORK);
  char line[16];
  return all_written(3, line, snprintf(line, sizeof line, "%d\n", ended)) ? 0 : NOBODY_ANSWERED;
}

/* cut FILE PART...: writes the parts of an answer to files of their own. The answer begins with a line that has the size of each. */
static int cut(int count, char **words) {
  int from = open(words[0], ONLY_READ), at = 0, to;
  ssize whole = from < 0 ? -1 : lseek(from, 0, 2);
  char line[128] = { 0 }, *next = line + 6;
  if (whole < 0 || lseek(from, 0, 0)) return NOBODY_ANSWERED;
  while (at + 1 < (int)sizeof line && read(from, line + at, 1) == 1 && line[at] && line[at] != '\n') at++;
  if (line[at] != '\n' || at < 6 || memcmp(line, "evolve", 6)) return NOBODY_ANSWERED;
  line[at] = 0, whole -= at + 1;
  for (int one = 1; one < count; one++) {
    char *digits = next + 1;
    if (*next != ' ' || *digits < '0' || *digits > '9') return NOBODY_ANSWERED;
    long size = strtol(digits, &next, 10);
    if (size < 0 || size > whole || next - digits > 9) return NOBODY_ANSWERED;
    if ((to = open(words[one], ONLY_WRITE | MAKE | ANEW, 0666)) < 0 || !copied(from, to, size) || close(to)) return NO_ROOM;
    whole -= size;
  }
  return *next || whole ? NOBODY_ANSWERED : 0;
}

int main(int count, char **words) {
  if (count > 4 && !strcmp(words[1], "open")) return opened(words + 2);
  if (count > 5 && !strcmp(words[1], "ask")) return asked(count - 2, words + 2);
  if (count > 3 && !strcmp(words[1], "cut")) return cut(count - 2, words + 2);
  return 2;
}
#endif
