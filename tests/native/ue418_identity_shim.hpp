// Stand-ins for the UE types used by the identity feature. The console test
// uses real WinHTTP, process handles and Core binaries. No Editor DLL is loaded.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define UNICODE
#include <windows.h>
#include <tlhelp32.h>
#include <winhttp.h>
#include <objbase.h>
#include <Python.h>
#include <algorithm>
#include <map>
#include <memory>
#include <string>
#include <vector>

#define ENGINE_MAJOR_VERSION 4
#define ENGINE_MINOR_VERSION 18
#define PLATFORM_WINDOWS 1
#define PLATFORM_64BITS 1
#define WITH_EDITOR 1
#define MAX_uint32 UINT32_MAX
#define RETURN_QUICK_DECLARE_CYCLE_STAT(...) return 0
using int32 = int;
using uint16 = unsigned short;
using uint32 = unsigned int;
using ANSICHAR = char;
using TStatId = int;
using FName = std::wstring;
enum class ESearchCase { CaseSensitive, IgnoreCase };

struct FString : std::wstring {
    using std::wstring::wstring;
    FString(const std::wstring& s) : std::wstring(s) {}
    FString(int n, const wchar_t* s) : std::wstring(s, n) {}
    const wchar_t* operator*() const { return c_str(); }
    int Len() const { return static_cast<int>(size()); }
    bool IsEmpty() const { return empty(); }
    bool Equals(const FString& rhs, ESearchCase mode) const {
        return mode == ESearchCase::IgnoreCase ? !_wcsicmp(c_str(), *rhs) : !wcscmp(c_str(), *rhs);
    }
    FString TrimStartAndEnd() const { return find_first_not_of(L" \t\r\n") == npos ? FString() : *this; }
    FString ToLower() const {
        FString s(*this);
        std::transform(begin(), end(), s.begin(), towlower);
        return s;
    }
    template<class... A> static FString Printf(const wchar_t* format, A... args) {
        wchar_t buf[512];
        swprintf_s(buf, format, args...);
        return buf;
    }
};
struct FUTF8ToTCHAR : FString {
    FUTF8ToTCHAR(const char* data, int n) {
        resize(MultiByteToWideChar(CP_UTF8, 0, data, n, nullptr, 0));
        MultiByteToWideChar(CP_UTF8, 0, data, n, &front(), Len());
    }
    int Length() const { return Len(); }
    const wchar_t* Get() const { return c_str(); }
};
template<class T> struct TArray : std::vector<T> {
    int Num() const { return static_cast<int>(this->size()); }
    T* GetData() { return this->data(); }
    void Append(T* p, int n) { this->insert(this->end(), p, p + n); }
    bool Contains(T x) { return std::find(this->begin(), this->end(), x) != this->end(); }
};
template<class T> struct TSharedPtr : std::shared_ptr<T> {
    using std::shared_ptr<T>::shared_ptr;
    bool IsValid() const { return this->get() != nullptr; }
    T* Get() const { return this->get(); }
};

// Deserialize through CPython's JSON module and expose only typed UE field reads.
enum class EJson { Number, String, Boolean };
struct FJsonObject;
struct FJsonValue {
    TSharedPtr<FJsonObject> Object;
    bool TryGetObject(const TSharedPtr<FJsonObject>*& out) { out = &Object; return Object.IsValid(); }
};
struct FJsonObject {
    std::shared_ptr<PyObject> value;
    TArray<TSharedPtr<FJsonValue>> rows;
    mutable std::map<FString, TSharedPtr<FJsonObject>> objects;
    explicit FJsonObject(PyObject* obj) : value(obj, Py_DecRef) { Py_INCREF(obj); }
    PyObject* field(const wchar_t* key) const {
        PyObject* name = PyUnicode_FromWideChar(key, -1);
        PyObject* result = PyDict_GetItem(value.get(), name);
        Py_DECREF(name);
        return result;
    }
    template<EJson Kind> bool HasTypedField(const wchar_t* key) const {
        PyObject* v = field(key);
        if (!v) return false;
        if (Kind == EJson::String) return PyUnicode_Check(v);
        if (Kind == EJson::Boolean) return PyBool_Check(v);
        return PyFloat_Check(v) || PyLong_CheckExact(v);
    }
    double GetNumberField(const wchar_t* key) const { return PyFloat_AsDouble(field(key)); }
    bool GetBoolField(const wchar_t* key) const { return field(key) == Py_True; }
    FString GetStringField(const wchar_t* key) const {
        Py_ssize_t n;
        wchar_t* data = PyUnicode_AsWideCharString(field(key), &n);
        FString result(data, n);
        PyMem_Free(data);
        return result;
    }
    bool TryGetObjectField(const wchar_t* key, const TSharedPtr<FJsonObject>*& out) const {
        PyObject* v = field(key);
        if (!v || !PyDict_Check(v)) return false;
        objects[key].reset(new FJsonObject(v));
        out = &objects[key];
        return true;
    }
    bool TryGetArrayField(const wchar_t* key, const TArray<TSharedPtr<FJsonValue>>*& out) {
        PyObject* list = field(key);
        if (!list || !PyList_Check(list)) return false;
        for (Py_ssize_t i = 0; i < PyList_Size(list); ++i) {
            PyObject* obj = PyList_GetItem(list, i);
            rows.emplace_back(new FJsonValue);
            if (PyDict_Check(obj)) rows.back()->Object.reset(new FJsonObject(obj));
        }
        out = &rows;
        return true;
    }
};
template<class = void> struct TJsonReaderFactory {
    static const FString& Create(const FString& body) { return body; }
};
struct FJsonSerializer {
    static bool Deserialize(const FString& text, TSharedPtr<FJsonObject>& out) {
        PyObject* json = PyImport_ImportModule("json");
        PyObject* body = PyUnicode_FromWideChar(*text, text.Len());
        PyObject* obj = PyObject_CallMethod(json, "loads", "O", body);
        Py_DECREF(body);
        Py_DECREF(json);
        if (!obj) { PyErr_Clear(); return false; }
        if (PyDict_Check(obj)) out.reset(new FJsonObject(obj));
        Py_DECREF(obj);
        return out.IsValid();
    }
};

struct FProcHandle {
    HANDLE handle = nullptr;
    FProcHandle() = default;
    explicit FProcHandle(HANDLE h) : handle(h) {}
    void Reset() { handle = nullptr; }
    bool IsValid() const { return handle != nullptr; }
};
struct FPlatformProcess {
    static uint32 GetCurrentProcessId() { return ::GetCurrentProcessId(); }
    static bool IsProcRunning(FProcHandle& h) { return WaitForSingleObject(h.handle, 0) == WAIT_TIMEOUT; }
    static void CloseProc(FProcHandle& h) { CloseHandle(h.handle); h.Reset(); }
    static void TerminateProc(FProcHandle&, bool) {} // pytest owns and reaps both children.
    static inline uint32 (*spawn)(const wchar_t*);
    static FProcHandle CreateProc(const wchar_t*, const wchar_t* args, bool, bool, bool, uint32* pid, int, void*, void*) {
        *pid = spawn(args);
        return FProcHandle(OpenProcess(SYNCHRONIZE, false, *pid));
    }
    struct FProcEnumerator {
        HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        PROCESSENTRY32 info{};
        ~FProcEnumerator() { CloseHandle(snapshot); }
        bool MoveNext() {
            if (info.dwSize) return Process32Next(snapshot, &info);
            info.dwSize = sizeof(info);
            return Process32First(snapshot, &info);
        }
        struct Entry {
            uint32 pid, parent;
            uint32 GetPID() const { return pid; }
            uint32 GetParentPID() const { return parent; }
        };
        Entry GetCurrent() { return {info.th32ProcessID, info.th32ParentProcessID}; }
    };
};

struct IModularFeature {};
struct IModularFeatures {
    std::vector<IModularFeature*> features;
    static IModularFeatures& Get() { static IModularFeatures registry; return registry; }
    void RegisterModularFeature(FName, IModularFeature* f) { features.push_back(f); }
    void UnregisterModularFeature(FName, IModularFeature* f) {
        features.erase(std::remove(features.begin(), features.end(), f), features.end());
    }
    template<class T> TArray<T*> GetModularFeatureImplementations(FName) {
        TArray<T*> list;
        for (auto f : features) list.push_back(static_cast<T*>(f));
        return list;
    }
};

inline bool IsInGameThread() { return true; }
inline bool GThreadPool = true;
struct FPlatformTime {
    static inline double now = 10;
    static double Seconds() { return now; }
};
template<class T> struct TUniquePtr : std::unique_ptr<T> {
    using std::unique_ptr<T>::unique_ptr;
    void Reset() { this->reset(); }
};
template<class T, class A> TUniquePtr<T> MakeUnique(const A& a) { return TUniquePtr<T>(new T(a)); }
struct FNonAbandonableTask {};
// Complete on demand on the Python caller's thread, with the GIL held.
template<class T> struct FAsyncTask {
    T job;
    static inline bool paused = false;
    template<class A> explicit FAsyncTask(const A& a) : job(a) {}
    void StartBackgroundTask() {}
    bool IsDone() { if (paused) return false; job.DoWork(); return true; }
    T& GetTask() { return job; }
    bool Cancel() { return true; }
    void EnsureCompletion(bool) {}
};
