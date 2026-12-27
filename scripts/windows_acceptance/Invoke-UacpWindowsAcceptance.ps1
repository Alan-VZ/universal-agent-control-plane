#Requires -Version 5.1
#Requires -Modules Microsoft.PowerShell.LocalAccounts
<#
.SYNOPSIS
Runs reviewed native acceptance only inside an explicitly authorized disposable GitHub runner.
.DESCRIPTION
Never imported by package installation or ordinary CI. Refusals, cleanup and evidence failures
remain failures. This script must not be run on a developer workstation.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory = $true)][string]$ReviewedSha,
    [Parameter(Mandatory = $true)][string]$FixtureResult,
    [bool]$AuthorizeRunnerProvisioning = $false,
    [Parameter(Mandatory = $true)][string]$EvidenceRoot,
    [switch]$FourCaseReproduction,
    [switch]$InitialSubmissionDiagnostic
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Script:RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Script:InstallRoot = 'C:\Program Files\UACP'
$Script:StateRoot = 'C:\ProgramData\UACP'
$Script:HistoricalBaseline = '45e7d67ccd60909dc8bac25924b90845fb152c86'
$Script:ApprovedSourceRevision = 'd62767cdd1596829fe324433e155b34fc130631a'
$Script:Nonce = [Guid]::NewGuid().ToString('N').Substring(0, 8)
$Script:Journal = [ordered]@{ roots = @(); users = @(); services = @(); processes = @(); events = @(); errors = @() }
$Script:Identities = @{}
$Script:Credentials = @{}
$Script:Launches = New-Object 'System.Collections.Generic.List[object]'
$Script:Events = New-Object 'System.Collections.Generic.List[object]'
$Script:Rows = @{}
$Script:ActiveAssertion = 'P01-install'
$Script:ProductionPassed = $false
$Script:ForcedTermination = $false
$Script:SourceBefore = $null
$Script:TracePath = $null
$Script:TraceOwnerPid = 0
$Script:EvidenceInitialized = $false
$Script:AdmissionPassed = $false
$Script:EvidenceInitializationError = $null
$Script:FourCaseReport = $null
$Script:FourCaseExitWitness = $null
$Script:ServiceWitnesses = @{}
$Script:SidecarOutput = $null
$Script:SetupDiagnostic = [ordered]@{
    phase = 'not_started'
    coordinator_identity = $null
    authority_identity = $null
    process_dacl_update_completed = $false
    token_open_completed = $false
    token_dacl_update_completed = $false
    process_handle_acquired = $false
    process_handle_close_attempted = $false
    process_handle_close_succeeded = $false
    process_handle_close_winerror = $null
    token_handle_acquired = $false
    token_handle_close_attempted = $false
    token_handle_close_succeeded = $false
    token_handle_close_winerror = $null
    original_error = $null
    diagnostic_evidence_error = $null
}
$Script:SourceContract = [ordered]@{
    historical_baseline = $Script:HistoricalBaseline
    approved_source_revision = $Script:ApprovedSourceRevision
    checked_out_sha = $null
    source_guard = 'not checked'
    working_tree_source_diff = @()
    committed_source_diff = @()
    untracked_source_files = @()
    working_tree_matches_approved_revision = $false
    committed_checkout_matches_approved_revision = $false
    installed_source_matches_approved_revision = $false
}
$Script:NativeCode = @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;

public static class UacpAcceptanceNative {
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct STARTUPINFO {
        public int cb; public string reserved; public string desktop; public string title;
        public int x,y,xSize,ySize,xChars,yChars,fill,flags; public short show,reserved2;
        public IntPtr reservedPointer,input,output,error;
    }
    [StructLayout(LayoutKind.Sequential)] struct PROCESS_INFORMATION {
        public IntPtr process,thread; public uint pid,tid;
    }
    [StructLayout(LayoutKind.Sequential)] struct SECURITY_ATTRIBUTES {
        public int length; public IntPtr descriptor; [MarshalAs(UnmanagedType.Bool)] public bool inherit;
    }
    [StructLayout(LayoutKind.Sequential)] public struct ServiceState {
        public uint type,state,controls,win32Exit,specificExit,checkpoint,waitHint,pid,flags;
    }
    public sealed class Snapshot {
        public string sid; public int pid; public string[] groups; public uint[] groupAttributes;
        public string[] privileges; public string[] privilegeStates;
    }
    public sealed class QueryRightsDiagnosticResult {
        public int pid;
        public uint processRequestedAccess;
        public bool processOpenSucceeded;
        public int processOpenWinerror;
        public bool processHandleAcquired;
        public bool processHandleCloseAttempted;
        public bool processHandleCloseSucceeded;
        public int processHandleCloseWinerror;
        public string processDaclBefore;
        public string processDaclAfter;
        public bool processDaclUpdateSucceeded;
        public int processDaclUpdateWinerror;
        public string processDaclUpdateIntent;
        public uint tokenRequestedAccess;
        public bool tokenOpenSucceeded;
        public int tokenOpenWinerror;
        public bool tokenHandleAcquired;
        public bool tokenHandleCloseAttempted;
        public bool tokenHandleCloseSucceeded;
        public int tokenHandleCloseWinerror;
        public string tokenDaclBefore;
        public string tokenDaclAfter;
        public bool tokenDaclUpdateSucceeded;
        public int tokenDaclUpdateWinerror;
        public string tokenDaclUpdateIntent;
        public string originalError;
        public string diagnosticError;
    }
    public sealed class ChildCleanupState {
        public int pid;
        public bool launchFailed;
        public bool aliveQueryAttempted;
        public bool aliveQuerySucceeded;
        public bool alive;
        public bool terminationAttempted;
        public bool terminationSucceeded;
        public bool threadCloseAttempted;
        public bool threadCloseSucceeded;
        public bool threadHandleRetained;
        public bool processCloseAttempted;
        public bool processCloseSucceeded;
        public bool processHandleRetained;
        public bool surviving;
        public bool survivalUnknown;
        public string[] errors = new string[0];
    }
    public interface IChildNative {
        Snapshot Observe(Child child);
        bool Alive(IntPtr process);
        void Terminate(IntPtr process);
        bool Close(IntPtr handle,out int winerror);
        void Resume(IntPtr thread);
    }
    public sealed class ChildNativeOutcomes : IChildNative {
        public Snapshot observation;
        public string observationError;
        public bool alive = true;
        public bool aliveAfterTermination;
        public string aliveError;
        public string terminateError;
        public bool threadCloseSucceeded = true;
        public bool processCloseSucceeded = true;
        public int closeWinerror = 6;
        public int observeCalls;
        public int aliveCalls;
        public int terminateCalls;
        public int threadCloseCalls;
        public int processCloseCalls;
        public int resumeCalls;
        bool terminated;
        public Snapshot Observe(Child child) {
            observeCalls++;
            if(!string.IsNullOrEmpty(observationError))
                throw new InvalidOperationException(observationError);
            return observation;
        }
        public bool Alive(IntPtr process) {
            aliveCalls++;
            if(!string.IsNullOrEmpty(aliveError))
                throw new InvalidOperationException(aliveError);
            return terminated ? aliveAfterTermination : alive;
        }
        public void Terminate(IntPtr process) {
            terminateCalls++;
            if(!string.IsNullOrEmpty(terminateError))
                throw new InvalidOperationException(terminateError);
            terminated=true;
        }
        public bool Close(IntPtr handle,out int winerror) {
            bool succeeded;
            if(handle==new IntPtr(202)) {
                threadCloseCalls++;
                succeeded=threadCloseSucceeded;
            } else {
                processCloseCalls++;
                succeeded=processCloseSucceeded;
            }
            winerror=succeeded ? 0 : closeWinerror;
            return succeeded;
        }
        public void Resume(IntPtr thread) { resumeCalls++; }
    }
    sealed class NativeChildOperations : IChildNative {
        public Snapshot Observe(Child child) {
            IntPtr observed;
            if(!OpenProcessToken(child.process,8,out observed)) Error("OpenProcessToken suspended child");
            try { return TokenSnapshot(observed,child.pid); }
            finally { CloseHandle(observed); }
        }
        public bool Alive(IntPtr process) {
            uint result=WaitForSingleObject(process,0);
            if(result==0) return false;
            if(result==258) return true;
            if(result==0xffffffff) Error("WaitForSingleObject child");
            throw new InvalidOperationException("WaitForSingleObject child returned "+result.ToString());
        }
        public void Terminate(IntPtr process) {
            if(!TerminateProcess(process,1)) Error("TerminateProcess");
        }
        public bool Close(IntPtr handle,out int winerror) {
            bool succeeded=NativeCloseHandle(handle);
            winerror=succeeded ? 0 : Marshal.GetLastWin32Error();
            return succeeded;
        }
        public void Resume(IntPtr thread) {
            if(ResumeThread(thread)==0xffffffff) Error("ResumeThread");
        }
    }
    public sealed class Child : IDisposable {
        public IntPtr process,thread; public int pid; public Snapshot token;
        readonly IChildNative native;
        readonly List<string> cleanupErrors=new List<string>();
        readonly ChildCleanupState cleanup=new ChildCleanupState();
        internal Child(IChildNative native,IntPtr process,IntPtr thread,int pid) {
            this.native=native;
            this.process=process;
            this.thread=thread;
            this.pid=pid;
            cleanup.pid=pid;
            cleanup.threadHandleRetained=thread!=IntPtr.Zero;
            cleanup.processHandleRetained=process!=IntPtr.Zero;
        }
        public ChildCleanupState CleanupState {
            get {
                cleanup.errors=cleanupErrors.ToArray();
                cleanup.threadHandleRetained=thread!=IntPtr.Zero;
                cleanup.processHandleRetained=process!=IntPtr.Zero;
                cleanup.surviving=cleanup.aliveQuerySucceeded && cleanup.alive && process!=IntPtr.Zero;
                cleanup.survivalUnknown=!cleanup.aliveQuerySucceeded && process!=IntPtr.Zero;
                return cleanup;
            }
        }
        void CleanupError(string error) { cleanupErrors.Add(error); }
        public void MarkLaunchFailed() { cleanup.launchFailed=true; }
        public void Resume() { native.Resume(thread); }
        public void VerifyAndResume(string expectedSid) {
            VerifyCredentialChild(token,expectedSid);
            Resume();
        }
        public uint Wait(int milliseconds) {
            long created,exited,kernel,user;
            if(!GetProcessTimes(process,out created,out exited,out kernel,out user)) Error("GetProcessTimes");
            long limit=created+TimeSpan.FromMilliseconds(milliseconds).Ticks;
            if(exited!=0 && exited>limit) throw new TimeoutException("Owned probe exceeded its absolute deadline");
            long remaining=(limit-DateTime.UtcNow.ToFileTimeUtc())/TimeSpan.TicksPerMillisecond;
            if(exited==0 && (remaining<=0 || WaitForSingleObject(process,(uint)remaining)!=0))
                throw new TimeoutException("Owned probe exceeded its absolute deadline");
            if(!GetProcessTimes(process,out created,out exited,out kernel,out user)) Error("GetProcessTimes");
            if(exited>limit) throw new TimeoutException("Owned probe exceeded its absolute deadline");
            uint code; if (!GetExitCodeProcess(process,out code)) Error("GetExitCodeProcess"); return code;
        }
        public bool Alive() {
            if(process==IntPtr.Zero) return false;
            cleanup.aliveQueryAttempted=true;
            cleanup.aliveQuerySucceeded=false;
            try {
                cleanup.alive=native.Alive(process);
                cleanup.aliveQuerySucceeded=true;
                return cleanup.alive;
            } catch(Exception error) {
                CleanupError("Alive: "+error.Message);
                throw;
            }
        }
        public void Terminate() {
            cleanup.terminationAttempted=true;
            try {
                native.Terminate(process);
                cleanup.terminationSucceeded=true;
            } catch(Exception error) {
                cleanup.terminationSucceeded=false;
                CleanupError("TerminateProcess: "+error.Message);
                throw;
            }
        }
        void Close(ref IntPtr handle,string name,bool threadHandle) {
            if(handle==IntPtr.Zero) return;
            if(threadHandle) {
                cleanup.threadCloseAttempted=true;
            } else {
                cleanup.processCloseAttempted=true;
            }
            int winerror;
            if(native.Close(handle,out winerror)) {
                handle=IntPtr.Zero;
                if(threadHandle) cleanup.threadCloseSucceeded=true;
                else cleanup.processCloseSucceeded=true;
                return;
            }
            CleanupError("CloseHandle("+name+"); winerror="+winerror.ToString());
            if(threadHandle) cleanup.threadCloseSucceeded=false;
            else cleanup.processCloseSucceeded=false;
            throw new Win32Exception(winerror,"CloseHandle("+name+")");
        }
        public void CloseThreadHandle() { Close(ref thread,"thread",true); }
        public void CloseProcessHandle() { Close(ref process,"process",false); }
        public void Dispose() {
            int initialErrors=cleanupErrors.Count;
            try { CloseThreadHandle(); } catch { }
            bool alive=true,known=false;
            try { alive=Alive(); known=true; } catch { }
            if(known && !alive) {
                try { CloseProcessHandle(); } catch { }
            } else if(known) {
                CleanupError("Dispose: process remains alive; process handle retained");
            }
            if(cleanupErrors.Count>initialErrors)
                throw new InvalidOperationException(string.Join("; ",cleanupErrors.GetRange(initialErrors,cleanupErrors.Count-initialErrors).ToArray()));
        }
    }
    public sealed class ChildLaunchException : Exception {
        public Child child;
        public Exception original;
        public string[] CleanupErrors {
            get { return child==null ? new string[0] : child.CleanupState.errors; }
        }
        public ChildLaunchException(Child child,Exception original)
            : base(original.Message+"; child cleanup retained separately",original) {
            this.child=child;
            this.original=original;
        }
    }
    public sealed class ChildLaunchFixtureResult {
        public Child child;
        public Exception error;
    }
    public sealed class Gate : IDisposable {
        public IntPtr handle;
        public void Signal() { if(!SetEvent(handle)) Error("SetEvent"); }
        public bool Wait(int milliseconds) { return WaitForSingleObject(handle,(uint)milliseconds)==0; }
        public void Dispose() { if(handle!=IntPtr.Zero) { CloseHandle(handle); handle=IntPtr.Zero; } }
    }
    public sealed class ExitWitness : IDisposable {
        IntPtr handle;
        public readonly int pid;
        internal ExitWitness(IntPtr handle,int pid) { this.handle=handle; this.pid=pid; }
        public uint Wait(int milliseconds) {
            if(handle==IntPtr.Zero) throw new InvalidOperationException("Exit witness already closed");
            uint result=WaitForSingleObject(handle,(uint)milliseconds);
            if(result==0xffffffff) Error("WaitForSingleObject service exit");
            return result;
        }
        public void Dispose() {
            if(handle!=IntPtr.Zero) {
                CloseHandle(handle);
                handle=IntPtr.Zero;
            }
        }
    }
    public static ExitWitness WatchProcessExit(int pid) {
        if(pid<=0) throw new ArgumentOutOfRangeException("pid");
        IntPtr handle=OpenProcess(0x100000,false,pid);
        if(handle==IntPtr.Zero) Error("OpenProcess service exit witness");
        return new ExitWitness(handle,pid);
    }
    static void Error(string api) { throw new Win32Exception(Marshal.GetLastWin32Error(),api); }
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool CreateProcessWithLogonW(string user,string domain,IntPtr password,uint logonFlags,
        string application,StringBuilder command,uint flags,IntPtr environment,string directory,
        ref STARTUPINFO startup,out PROCESS_INFORMATION information);
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool CreateProcessAsUserW(IntPtr token,string application,StringBuilder command,
        IntPtr processAttributes,IntPtr threadAttributes,bool inherit,uint flags,IntPtr environment,
        string directory,ref STARTUPINFO startup,out PROCESS_INFORMATION information);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool OpenProcessToken(IntPtr process,uint access,out IntPtr token);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool DuplicateTokenEx(IntPtr token,uint access,IntPtr attributes,int level,int type,out IntPtr duplicate);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool GetTokenInformation(IntPtr token,int type,IntPtr buffer,int size,out int required);
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool LookupPrivilegeNameW(string system,IntPtr luid,StringBuilder name,ref int length);
    [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr OpenProcess(uint access,bool inherit,int pid);
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll",EntryPoint="CloseHandle",SetLastError=true)] static extern bool NativeCloseHandle(IntPtr handle);
    static void CloseHandle(IntPtr handle) { if(!NativeCloseHandle(handle)) Error("CloseHandle"); }
    [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(IntPtr thread);
    [DllImport("kernel32.dll",SetLastError=true)] static extern uint WaitForSingleObject(IntPtr handle,uint milliseconds);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr process,out uint code);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetProcessTimes(IntPtr process,out long created,out long exited,out long kernel,out long user);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateProcess(IntPtr process,uint code);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr CreateEventW(ref SECURITY_ATTRIBUTES attributes,bool manual,bool initial,string name);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetEvent(IntPtr handle);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool GetKernelObjectSecurity(IntPtr handle,uint information,byte[] descriptor,uint length,out uint required);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool SetKernelObjectSecurity(IntPtr handle,uint information,byte[] descriptor);
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr OpenSCManagerW(string machine,string database,uint access);
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr CreateServiceW(IntPtr manager,string name,string display,uint access,uint type,
        uint start,uint error,string command,string group,IntPtr tag,string dependencies,string account,string password);
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr OpenServiceW(IntPtr manager,string name,uint access);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool DeleteService(IntPtr service);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool ChangeServiceConfigW(IntPtr service,uint type,uint start,uint error,
        [MarshalAs(UnmanagedType.LPWStr)]string command,string group,IntPtr tag,string dependencies,string account,string password,string display);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool QueryServiceStatusEx(IntPtr service,int level,out ServiceState status,int size,out int required);
    [DllImport("advapi32.dll",EntryPoint="CloseServiceHandle",SetLastError=true)] static extern bool NativeCloseServiceHandle(IntPtr handle);
    static void CloseServiceHandle(IntPtr handle) { if(!NativeCloseServiceHandle(handle)) Error("CloseServiceHandle"); }
    static Snapshot TokenSnapshot(IntPtr token,int pid) {
        List<string> groups=new List<string>();
        using(WindowsIdentity identity=new WindowsIdentity(token)) {
            if(identity.User==null) throw new InvalidOperationException("Token identity unavailable");
            int required; GetTokenInformation(token,2,IntPtr.Zero,0,out required);
            if(required<=0) Error("GetTokenInformation groups size");
            IntPtr groupBuffer=Marshal.AllocHGlobal(required);
            List<uint> attributes=new List<uint>();
            try {
                if(!GetTokenInformation(token,2,groupBuffer,required,out required)) Error("GetTokenInformation groups");
                int count=Marshal.ReadInt32(groupBuffer), start=IntPtr.Size==8 ? 8 : 4, step=IntPtr.Size==8 ? 16 : 8;
                if(count<0 || count>4096 || start+count*step>required) throw new InvalidOperationException("Invalid group count");
                for(int i=0;i<count;i++) {
                    IntPtr entry=IntPtr.Add(groupBuffer,start+i*step);
                    groups.Add(new SecurityIdentifier(Marshal.ReadIntPtr(entry)).Value);
                    attributes.Add((uint)Marshal.ReadInt32(entry,IntPtr.Size));
                }
            } finally { Marshal.FreeHGlobal(groupBuffer); }
            GetTokenInformation(token,3,IntPtr.Zero,0,out required);
            if(required<=0) Error("GetTokenInformation size");
            IntPtr buffer=Marshal.AllocHGlobal(required);
            List<string> privileges=new List<string>();
            List<string> privilegeStates=new List<string>();
            try {
                if(!GetTokenInformation(token,3,buffer,required,out required)) Error("GetTokenInformation privileges");
                int count=Marshal.ReadInt32(buffer);
                if(count<0 || count>1024) throw new InvalidOperationException("Invalid privilege count");
                for(int i=0;i<count;i++) {
                    IntPtr luid=IntPtr.Add(buffer,4+i*12); int length=0;
                    LookupPrivilegeNameW(null,luid,null,ref length);
                    StringBuilder name=new StringBuilder(length+1);
                    if(!LookupPrivilegeNameW(null,luid,name,ref length)) Error("LookupPrivilegeNameW");
                    privileges.Add(name.ToString());
                    uint privilegeAttributes=(uint)Marshal.ReadInt32(buffer,12+i*12);
                    privilegeStates.Add(name.ToString()+"="+privilegeAttributes.ToString("X8"));
                }
                return new Snapshot {sid=identity.User.Value,pid=pid,groups=groups.ToArray(),groupAttributes=attributes.ToArray(),privileges=privileges.ToArray(),privilegeStates=privilegeStates.ToArray()};
            } finally { Marshal.FreeHGlobal(buffer); }
        }
    }
    public static Snapshot Observe(int pid) {
        IntPtr process=pid==0 ? GetCurrentProcess() : OpenProcess(0x1000,false,pid);
        if(process==IntPtr.Zero) Error("OpenProcess observe");
        IntPtr token=IntPtr.Zero;
        try { if(!OpenProcessToken(process,8,out token)) Error("OpenProcessToken observe");
            return TokenSnapshot(token,pid==0 ? System.Diagnostics.Process.GetCurrentProcess().Id : pid);
        } finally { if(token!=IntPtr.Zero) CloseHandle(token); if(pid!=0) CloseHandle(process); }
    }
    static Exception CleanupFailedChild(Child child,Exception original,bool allowTermination=true) {
        child.MarkLaunchFailed();
        bool alive=false,known=false;
        try {
            alive=child.Alive();
            known=true;
            if(alive && allowTermination) {
                try { child.Terminate(); }
                catch { }
            }
        } catch { }
        if(child.CleanupState.terminationSucceeded) {
            try {
                alive=child.Alive();
                known=true;
            } catch {
                known=false;
            }
        }
        try { child.CloseThreadHandle(); } catch { }
        if(known && !alive) {
            try { child.CloseProcessHandle(); } catch { }
        }
        return new ChildLaunchException(child,original);
    }
    static void VerifyCredentialChild(Snapshot snapshot,string expectedSid) {
        if(snapshot==null || snapshot.sid==null)
            throw new InvalidOperationException("Suspended credential child identity unavailable");
        if(!string.Equals(snapshot.sid,expectedSid,StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Suspended credential child identity mismatch");
        if(snapshot.groups!=null && Array.IndexOf(snapshot.groups,"S-1-5-32-544")>=0)
            throw new InvalidOperationException("Suspended credential child is a member of Administrators");
        if(snapshot.privileges!=null && Array.IndexOf(snapshot.privileges,"SeDebugPrivilege")>=0)
            throw new InvalidOperationException("Suspended credential child holds SeDebugPrivilege");
    }
    static Child CompleteLaunch(
        PROCESS_INFORMATION information,int pid,string expectedSid,IChildNative native,bool allowTermination=true
    ) {
        Child child=new Child(native,information.process,information.thread,pid);
        try {
            child.token=native.Observe(child);
            if(expectedSid!=null) VerifyCredentialChild(child.token,expectedSid);
            return child;
        } catch(Exception original) {
            throw CleanupFailedChild(child,original,allowTermination);
        }
    }
    static Child LaunchWithToken(IntPtr token,string executable,string arguments,string directory,string[] environment) {
        string block=String.Join("\0",environment)+"\0";
        IntPtr env=Marshal.StringToHGlobalUni(block);
        STARTUPINFO startup=new STARTUPINFO(); startup.cb=Marshal.SizeOf(typeof(STARTUPINFO)); startup.desktop="";
        PROCESS_INFORMATION information;
        try {
            if(!CreateProcessAsUserW(token,executable,new StringBuilder("\""+executable+"\" "+arguments),
                IntPtr.Zero,IntPtr.Zero,false,0x08000404,env,directory,ref startup,out information)) Error("CreateProcessAsUserW");
        } finally { Marshal.FreeHGlobal(env); }
        return CompleteLaunch(information,(int)information.pid,null,new NativeChildOperations());
    }
    public static Child Credential(
        string user,string expectedSid,IntPtr password,string executable,string arguments,
        string directory,string[] environment
    ) {
        return Credential(user,expectedSid,password,executable,arguments,directory,environment,true);
    }
    public static Child Credential(
        string user,string expectedSid,IntPtr password,string executable,string arguments,
        string directory,string[] environment,bool allowTermination
    ) {
        string block=String.Join("\0",environment)+"\0";
        IntPtr env=Marshal.StringToHGlobalUni(block);
        STARTUPINFO startup=new STARTUPINFO(); startup.cb=Marshal.SizeOf(typeof(STARTUPINFO)); startup.desktop="";
        PROCESS_INFORMATION information;
        try {
            if(!CreateProcessWithLogonW(user,".",password,0,executable,new StringBuilder("\""+executable+"\" "+arguments),
                0x08000404,env,directory,ref startup,out information)) Error("CreateProcessWithLogonW");
        } finally { Marshal.FreeHGlobal(env); }
        return CompleteLaunch(
            information,(int)information.pid,expectedSid,new NativeChildOperations(),allowTermination
        );
    }
    public static Child ServiceToken(int pid,string executable,string arguments,string directory,string[] environment) {
        IntPtr process=OpenProcess(0x1000,false,pid), token=IntPtr.Zero, duplicate=IntPtr.Zero;
        if(process==IntPtr.Zero) Error("OpenProcess service token");
        try {
            if(!OpenProcessToken(process,0xb,out token)) Error("OpenProcessToken service duplicate");
            if(!DuplicateTokenEx(token,0xb,IntPtr.Zero,2,1,out duplicate)) Error("DuplicateTokenEx");
            return LaunchWithToken(duplicate,executable,arguments,directory,environment);
        } finally { if(duplicate!=IntPtr.Zero) CloseHandle(duplicate); if(token!=IntPtr.Zero) CloseHandle(token); CloseHandle(process); }
    }
    public static ChildLaunchFixtureResult ExerciseCredentialLaunch(
        ChildNativeOutcomes outcomes,string expectedSid
    ) {
        return ExerciseCredentialLaunch(outcomes,expectedSid,true);
    }
    public static ChildLaunchFixtureResult ExerciseCredentialLaunch(
        ChildNativeOutcomes outcomes,string expectedSid,bool allowTermination
    ) {
        PROCESS_INFORMATION information=new PROCESS_INFORMATION {
            process=new IntPtr(101),thread=new IntPtr(202),pid=424242,tid=424243
        };
        ChildLaunchFixtureResult result=new ChildLaunchFixtureResult();
        try {
            result.child=CompleteLaunch(information,(int)information.pid,expectedSid,outcomes,allowTermination);
            result.child.VerifyAndResume(expectedSid);
        } catch(Exception error) {
            result.error=error;
            ChildLaunchException launchError=error as ChildLaunchException;
            if(launchError!=null) result.child=launchError.child;
            else if(result.child!=null) {
                try { throw CleanupFailedChild(result.child,error,allowTermination); }
                catch(Exception cleanupError) {
                    result.error=cleanupError;
                    result.child=((ChildLaunchException)cleanupError).child;
                }
            }
        }
        return result;
    }
    static string SecurityDescriptorSnapshot(IntPtr handle) {
        uint required;
        const uint ownerGroupDacl=7;
        if(!GetKernelObjectSecurity(handle,ownerGroupDacl,null,0,out required) && Marshal.GetLastWin32Error()!=122)
            throw new Win32Exception(Marshal.GetLastWin32Error(),"GetKernelObjectSecurity snapshot");
        if(required==0) throw new InvalidOperationException("Security descriptor snapshot size unavailable");
        byte[] bytes=new byte[required];
        if(!GetKernelObjectSecurity(handle,ownerGroupDacl,bytes,required,out required))
            throw new Win32Exception(Marshal.GetLastWin32Error(),"GetKernelObjectSecurity snapshot");
        return new RawSecurityDescriptor(bytes,0).GetSddlForm(AccessControlSections.Owner |
            AccessControlSections.Group | AccessControlSections.Access);
    }
    public static QueryRightsDiagnosticResult QueryRightsObservation(int pid) {
        var result=new QueryRightsDiagnosticResult {
            pid=pid, processRequestedAccess=0x61000, tokenRequestedAccess=0x60008
        };
        IntPtr process=IntPtr.Zero,token=IntPtr.Zero;
        try {
            process=OpenProcess(0x61000,false,pid);
            if(process==IntPtr.Zero) {
                result.processOpenWinerror=Marshal.GetLastWin32Error();
                return result;
            }
            result.processOpenSucceeded=true;
            result.processHandleAcquired=true;
            try { result.processDaclBefore=SecurityDescriptorSnapshot(process); }
            catch(Exception error) { result.diagnosticError="process_before="+error.Message; }
            try { result.processDaclAfter=SecurityDescriptorSnapshot(process); }
            catch(Exception error) { result.diagnosticError=(result.diagnosticError==null ? "" : result.diagnosticError+"; ")+"process_after="+error.Message; }
            if(!OpenProcessToken(process,0x60008,out token)) {
                result.tokenOpenWinerror=Marshal.GetLastWin32Error();
                return result;
            }
            result.tokenOpenSucceeded=true;
            result.tokenHandleAcquired=true;
            try { result.tokenDaclBefore=SecurityDescriptorSnapshot(token); }
            catch(Exception error) { result.diagnosticError=(result.diagnosticError==null ? "" : result.diagnosticError+"; ")+"token_before="+error.Message; }
            try { result.tokenDaclAfter=SecurityDescriptorSnapshot(token); }
            catch(Exception error) { result.diagnosticError=(result.diagnosticError==null ? "" : result.diagnosticError+"; ")+"token_after="+error.Message; }
        } catch(Exception error) {
            result.diagnosticError=(result.diagnosticError==null ? "" : result.diagnosticError+"; ")+error.Message;
        } finally {
            if(token!=IntPtr.Zero) {
                result.tokenHandleCloseAttempted=true;
                if(NativeCloseHandle(token)) result.tokenHandleCloseSucceeded=true;
                else result.tokenHandleCloseWinerror=Marshal.GetLastWin32Error();
                token=IntPtr.Zero;
            }
            if(process!=IntPtr.Zero) {
                result.processHandleCloseAttempted=true;
                if(NativeCloseHandle(process)) result.processHandleCloseSucceeded=true;
                else result.processHandleCloseWinerror=Marshal.GetLastWin32Error();
                process=IntPtr.Zero;
            }
        }
        return result;
    }
    public static Gate Event(string name,string sddl) {
        RawSecurityDescriptor descriptor=new RawSecurityDescriptor(sddl); byte[] bytes=new byte[descriptor.BinaryLength];
        descriptor.GetBinaryForm(bytes,0); IntPtr buffer=Marshal.AllocHGlobal(bytes.Length);
        try {
            Marshal.Copy(bytes,0,buffer,bytes.Length);
            SECURITY_ATTRIBUTES attributes=new SECURITY_ATTRIBUTES {length=Marshal.SizeOf(typeof(SECURITY_ATTRIBUTES)),descriptor=buffer,inherit=false};
            IntPtr handle=CreateEventW(ref attributes,true,false,name); if(handle==IntPtr.Zero) Error("CreateEventW");
            if(Marshal.GetLastWin32Error()==183) { CloseHandle(handle); throw new InvalidOperationException("Gate name already exists"); }
            return new Gate {handle=handle};
        } finally { Marshal.FreeHGlobal(buffer); }
    }
    public static void Register(string name,string command) {
        IntPtr manager=OpenSCManagerW(null,null,2); if(manager==IntPtr.Zero) Error("OpenSCManagerW create");
        try {
            IntPtr service=CreateServiceW(manager,name,name,0xf01ff,0x10,3,1,command,null,IntPtr.Zero,null,"NT SERVICE\\"+name,null);
            if(service==IntPtr.Zero) Error("CreateServiceW"); CloseServiceHandle(service);
        } finally { CloseServiceHandle(manager); }
    }
    public static ServiceState State(string name) {
        IntPtr manager=OpenSCManagerW(null,null,1); if(manager==IntPtr.Zero) Error("OpenSCManagerW query");
        try {
            IntPtr service=OpenServiceW(manager,name,4); if(service==IntPtr.Zero) Error("OpenServiceW query");
            try { ServiceState state; int required;
                if(!QueryServiceStatusEx(service,0,out state,Marshal.SizeOf(typeof(ServiceState)),out required)) Error("QueryServiceStatusEx");
                return state;
            } finally { CloseServiceHandle(service); }
        } finally { CloseServiceHandle(manager); }
    }
    public static void Configure(string name,string command) {
        IntPtr manager=OpenSCManagerW(null,null,1); if(manager==IntPtr.Zero) Error("OpenSCManagerW configure");
        try {
            IntPtr service=OpenServiceW(manager,name,2); if(service==IntPtr.Zero) Error("OpenServiceW configure");
            try { if(!ChangeServiceConfigW(service,0xffffffff,0xffffffff,0xffffffff,command,null,IntPtr.Zero,null,null,null,null)) Error("ChangeServiceConfigW"); }
            finally { CloseServiceHandle(service); }
        } finally { CloseServiceHandle(manager); }
    }
    public static void Remove(string name) {
        IntPtr manager=OpenSCManagerW(null,null,1); if(manager==IntPtr.Zero) Error("OpenSCManagerW delete");
        try {
            IntPtr service=OpenServiceW(manager,name,0x10000); if(service==IntPtr.Zero) Error("OpenServiceW delete");
            try { if(!DeleteService(service)) Error("DeleteService"); } finally { CloseServiceHandle(service); }
        } finally { CloseServiceHandle(manager); }
    }
}

// Shared by coordinator writes and isolated filesystem proofs.
public sealed class UacpJsonPublication : IDisposable {
    public const int RenameClass=3;
    public const uint StageAccess=0xc00f0000,StageShare=5,StageFlags=0x00200000;
    public const uint GuardAccess=0xc0010000,GuardShare=0,GuardFlags=0x04200000;
    public const uint DirectoryAccess=0x20001,DirectoryShare=3,DirectoryFlags=0x02200000;
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct RenameInfo {
        public uint replace; public IntPtr root; public uint length; public char name;
    }
    [StructLayout(LayoutKind.Sequential)] struct FileInfo {
        public uint attributes; public System.Runtime.InteropServices.ComTypes.FILETIME created,accessed,written;
        public uint volume,sizeHigh,sizeLow,links,indexHigh,indexLow;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern Microsoft.Win32.SafeHandles.SafeFileHandle CreateFileW(string path,uint access,uint share,
        IntPtr security,uint creation,uint flags,IntPtr template);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle handle,out FileInfo info);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool SetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle handle,
        int information,IntPtr buffer,uint length);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool WriteFile(Microsoft.Win32.SafeHandles.SafeFileHandle handle,byte[] data,uint count,out uint written,IntPtr overlapped);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool FlushFileBuffers(Microsoft.Win32.SafeHandles.SafeFileHandle handle);
    [DllImport("advapi32.dll")]
    static extern uint GetSecurityInfo(Microsoft.Win32.SafeHandles.SafeFileHandle handle,int type,uint information,
        out IntPtr owner,out IntPtr group,out IntPtr dacl,out IntPtr sacl,out IntPtr descriptor);
    [DllImport("advapi32.dll")]
    static extern uint SetSecurityInfo(Microsoft.Win32.SafeHandles.SafeFileHandle handle,int type,uint information,
        IntPtr owner,IntPtr group,IntPtr dacl,IntPtr sacl);
    [DllImport("advapi32.dll")] static extern uint GetSecurityDescriptorLength(IntPtr descriptor);
    [DllImport("advapi32.dll")] static extern bool GetSecurityDescriptorOwner(IntPtr descriptor,out IntPtr owner,out bool defaulted);
    [DllImport("advapi32.dll")] static extern bool GetSecurityDescriptorGroup(IntPtr descriptor,out IntPtr group,out bool defaulted);
    [DllImport("advapi32.dll")] static extern bool GetSecurityDescriptorDacl(IntPtr descriptor,out bool present,out IntPtr dacl,out bool defaulted);
    [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr LocalFree(IntPtr memory);
    readonly List<Microsoft.Win32.SafeHandles.SafeFileHandle> directories=new List<Microsoft.Win32.SafeHandles.SafeFileHandle>();
    readonly List<string> directoryPaths=new List<string>();
    Microsoft.Win32.SafeHandles.SafeFileHandle guard,stage;
    RawSecurityDescriptor expected;
    byte[] payload;
    string initialIdentity,parentSecurity;
    bool prepared,sealedContent,ownsStage;
    public readonly string Root;
    public string Destination { get; private set; }
    public string GuardPath { get; private set; }
    public string Temporary { get; private set; }
    public string StageIdentity { get; private set; }
    public string ExpectedSddl { get; private set; }
    public string StagedSddl { get; private set; }
    public string PublishedSddl { get; private set; }
    public string ParentSddl { get; private set; }
    public string State { get; private set; }
    public string Phase { get; private set; }
    public string ObservationError { get; private set; }
    public bool ApiSucceeded { get; private set; }
    public bool PublicationAttempted { get; private set; }
    public bool Disposed { get; private set; }
    public bool GuardOwned { get; private set; }
    public int HandlesOpened { get; private set; }
    public int HandlesClosed { get; private set; }
    public int NativeError { get; private set; }
    readonly List<string> cleanupErrors=new List<string>();
    public string[] CleanupErrors { get { return cleanupErrors.ToArray(); } }
    public static int NameOffset { get { return (int)Marshal.OffsetOf(typeof(RenameInfo),"name"); } }
    public static int RootOffset { get { return (int)Marshal.OffsetOf(typeof(RenameInfo),"root"); } }
    public static int LengthOffset { get { return (int)Marshal.OffsetOf(typeof(RenameInfo),"length"); } }
    public static int HeaderSize { get { return Marshal.SizeOf(typeof(RenameInfo)); } }

    public UacpJsonPublication(string root,string destination) {
        State="not_published"; Phase="created";
        Root=System.IO.Path.GetFullPath(root).TrimEnd('\\');
        Destination=destination;
        if(!String.IsNullOrEmpty(destination) && destination.Length>=3 && destination.Substring(2).IndexOf(':')<0)
            GuardPath=System.IO.Path.Combine(System.IO.Path.GetDirectoryName(System.IO.Path.GetFullPath(destination)),
                ".uacp-json-publication.guard");
    }
    void Fail(string message) { throw new InvalidOperationException(message); }
    void NativeFailure(string api,int code) { NativeError=code; throw new Win32Exception(code,api); }
    Microsoft.Win32.SafeHandles.SafeFileHandle Open(string path,uint access,uint share,uint creation,uint flags) {
        Microsoft.Win32.SafeHandles.SafeFileHandle handle=CreateFileW(path,access,share,IntPtr.Zero,creation,flags,IntPtr.Zero);
        if(handle.IsInvalid) { int error=Marshal.GetLastWin32Error(); handle.Dispose(); NativeFailure("CreateFileW",error); }
        HandlesOpened++; return handle;
    }
    void Close(Microsoft.Win32.SafeHandles.SafeFileHandle handle) {
        if(handle!=null && !handle.IsClosed) { handle.Dispose(); HandlesClosed++; }
    }
    static FileInfo Information(Microsoft.Win32.SafeHandles.SafeFileHandle handle) {
        FileInfo result;
        if(!GetFileInformationByHandle(handle,out result)) throw new Win32Exception(Marshal.GetLastWin32Error(),"GetFileInformationByHandle");
        return result;
    }
    static string Identity(Microsoft.Win32.SafeHandles.SafeFileHandle handle) {
        FileInfo info=Information(handle); return info.volume+":"+info.indexHigh+":"+info.indexLow;
    }
    static RawSecurityDescriptor Security(Microsoft.Win32.SafeHandles.SafeFileHandle handle) {
        IntPtr owner,group,dacl,sacl,descriptor;
        uint error=GetSecurityInfo(handle,1,7,out owner,out group,out dacl,out sacl,out descriptor);
        if(error!=0) throw new Win32Exception((int)error,"GetSecurityInfo");
        try {
            byte[] data=new byte[GetSecurityDescriptorLength(descriptor)];
            Marshal.Copy(descriptor,data,0,data.Length); return new RawSecurityDescriptor(data,0);
        } finally {
            if(LocalFree(descriptor)!=IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error(),"LocalFree security descriptor");
        }
    }
    static string Normalized(RawSecurityDescriptor descriptor) {
        byte[] data=new byte[descriptor.BinaryLength]; descriptor.GetBinaryForm(data,0);
        RawSecurityDescriptor copy=new RawSecurityDescriptor(data,0);
        copy.SetFlags(copy.ControlFlags & ~ControlFlags.DiscretionaryAclAutoInherited);
        return copy.GetSddlForm(AccessControlSections.All);
    }
    static string AclBytes(RawAcl acl) {
        if(acl==null) throw new InvalidOperationException("NULL DACL unsupported");
        byte[] bytes=new byte[acl.BinaryLength]; acl.GetBinaryForm(bytes,0); return Convert.ToBase64String(bytes);
    }
    static void Regular(Microsoft.Win32.SafeHandles.SafeFileHandle handle,bool directory) {
        FileInfo info=Information(handle);
        if((info.attributes & (0x400U|0x4000U))!=0 || ((info.attributes & 0x10U)!=0)!=directory)
            throw new InvalidOperationException("Reparse, encrypted or nonregular path unsupported");
        if(!directory && info.links!=1) throw new InvalidOperationException("Multiple links unsupported");
    }
    static string DirectoryDiagnostic(string destination,string directory,string sid,string mask,string flags) {
        return "destination="+destination+"; checked_directory="+directory+"; offending_sid="+sid+
            "; access_mask="+mask+"; ace_flags="+flags;
    }
    static void Trusted(RawSecurityDescriptor descriptor,string destination,string directory) {
        string user;
        using(WindowsIdentity identity=WindowsIdentity.GetCurrent()) {
            if(identity.User==null) throw new InvalidOperationException("Current token SID unavailable");
            user=identity.User.Value;
        }
        Func<string,bool> trusted=sid=>sid==user || sid=="S-1-5-18" || sid=="S-1-5-32-544";
        if(descriptor.Owner==null || !trusted(descriptor.Owner.Value) || descriptor.DiscretionaryAcl==null)
            throw new InvalidOperationException("Publication directory ownership/DACL is untrusted; "+
                DirectoryDiagnostic(destination,directory,
                    descriptor.Owner==null ? "unavailable" : descriptor.Owner.Value,"unavailable","unavailable"));
        foreach(GenericAce ace in descriptor.DiscretionaryAcl) {
            CommonAce entry=ace as CommonAce;
            if(entry==null || entry.IsCallback)
                throw new InvalidOperationException("Unsupported directory ACE; "+
                    DirectoryDiagnostic(destination,directory,"unavailable","unavailable",
                        "0x"+((int)ace.AceFlags).ToString("X2")));
            if(entry.AceQualifier==AceQualifier.AccessAllowed && ((uint)entry.AccessMask & 0x500d0156U)!=0 &&
                !trusted(entry.SecurityIdentifier.Value) && entry.SecurityIdentifier.Value!="S-1-3-4") {
                throw new InvalidOperationException("Untrusted directory mutation grant; "+
                    DirectoryDiagnostic(destination,directory,entry.SecurityIdentifier.Value,
                        "0x"+unchecked((uint)entry.AccessMask).ToString("X8"),
                        entry.AceFlags.ToString()+" (0x"+((int)entry.AceFlags).ToString("X2")+")"));
            }
        }
    }
    void ApplySecurity() {
        RawSecurityDescriptor current=Security(stage);
        uint sections=0;
        if(current.Owner!=expected.Owner) sections|=1;
        if(current.Group!=expected.Group) sections|=2;
        if(AclBytes(current.DiscretionaryAcl)!=AclBytes(expected.DiscretionaryAcl) ||
            (current.ControlFlags & ControlFlags.DiscretionaryAclProtected)!=(expected.ControlFlags & ControlFlags.DiscretionaryAclProtected))
            sections|=4 | ((expected.ControlFlags & ControlFlags.DiscretionaryAclProtected)!=0 ? 0x80000000U : 0x20000000U);
        if(sections!=0) {
            byte[] bytes=new byte[expected.BinaryLength]; expected.GetBinaryForm(bytes,0);
            IntPtr buffer=Marshal.AllocHGlobal(bytes.Length);
            try {
                Marshal.Copy(bytes,0,buffer,bytes.Length);
                IntPtr owner=IntPtr.Zero,group=IntPtr.Zero,dacl=IntPtr.Zero; bool defaulted,present;
                if(!GetSecurityDescriptorOwner(buffer,out owner,out defaulted) ||
                    !GetSecurityDescriptorGroup(buffer,out group,out defaulted) ||
                    !GetSecurityDescriptorDacl(buffer,out present,out dacl,out defaulted) || !present || dacl==IntPtr.Zero)
                    Fail("Required security descriptor sections unavailable");
                uint error=SetSecurityInfo(stage,1,sections,owner,group,dacl,IntPtr.Zero);
                if(error!=0) NativeFailure("SetSecurityInfo staged file",(int)error);
            } finally { Marshal.FreeHGlobal(buffer); }
        }
        StagedSddl=Normalized(Security(stage));
        if(StagedSddl!=ExpectedSddl) Fail("Staged security differs from required descriptor");
    }
    public void Prepare(string requiredOwner) {
        if(Phase!="created" || Disposed) Fail("Publication session cannot be reused");
        Phase="support_checks";
        if(String.IsNullOrEmpty(Destination) || Destination.Length<3 ||
            Destination.StartsWith("\\\\",StringComparison.Ordinal) ||
            Destination.Substring(2).IndexOf(':')>=0 || !Destination.EndsWith(".json",StringComparison.OrdinalIgnoreCase))
            Fail("Unsupported destination path");
        Destination=System.IO.Path.GetFullPath(Destination);
        if(!Destination.StartsWith(Root+"\\",StringComparison.OrdinalIgnoreCase)) Fail("Unsupported destination path");
        if(Root.Equals(System.IO.Path.GetPathRoot(Destination).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase))
            Fail("Filesystem-root publication unsupported");
        GuardPath=System.IO.Path.Combine(System.IO.Path.GetDirectoryName(Destination),".uacp-json-publication.guard");
        System.IO.DriveInfo drive=new System.IO.DriveInfo(System.IO.Path.GetPathRoot(Destination));
        if(drive.DriveType!=System.IO.DriveType.Fixed || drive.DriveFormat!="NTFS") Fail("Local fixed NTFS required");
        string parent=System.IO.Path.GetDirectoryName(Destination),directory=Root;
        while(true) {
            var handle=Open(directory,DirectoryAccess,DirectoryShare,3,DirectoryFlags);
            directories.Add(handle); directoryPaths.Add(directory);
            Regular(handle,true); Trusted(Security(handle),Destination,directory);
            if(directory.Equals(parent,StringComparison.OrdinalIgnoreCase)) break;
            string suffix=parent.Substring(directory.Length+1);
            directory=System.IO.Path.Combine(directory,suffix.Split('\\')[0]);
        }
        ParentSddl=Security(directories[directories.Count-1]).GetSddlForm(AccessControlSections.All);
        parentSecurity=Normalized(Security(directories[directories.Count-1]));
        Phase="guard";
        // CREATE_NEW plus delete-on-close: never open, adopt or remove an existing guard.
        guard=Open(GuardPath,GuardAccess,GuardShare,1,GuardFlags); GuardOwned=true;
        Regular(guard,false);
        Phase="destination";
        var destination=CreateFileW(Destination,0x20000,7,IntPtr.Zero,3,0x00200000,IntPtr.Zero);
        if(destination.IsInvalid) {
            int error=Marshal.GetLastWin32Error(); destination.Dispose();
            if(error!=2) NativeFailure("CreateFileW destination",error);
        } else {
            HandlesOpened++;
            try { Regular(destination,false); initialIdentity=Identity(destination); expected=Security(destination); }
            finally { Close(destination); }
        }
        Phase="stage";
        Temporary=Destination+"."+Guid.NewGuid().ToString("N")+".tmp";
        stage=Open(Temporary,StageAccess,StageShare,1,StageFlags); ownsStage=true;
        Regular(stage,false); StageIdentity=Identity(stage);
        if(expected==null) expected=Security(stage);
        if(!String.IsNullOrEmpty(requiredOwner)) expected.Owner=new SecurityIdentifier(requiredOwner);
        if(expected.Owner==null || expected.Group==null || expected.DiscretionaryAcl==null) Fail("Incomplete required security");
        ExpectedSddl=Normalized(expected); ApplySecurity(); prepared=true; Phase="prepared";
    }
    public void Seal(string json) {
        if(!prepared || sealedContent || Disposed) Fail("Staging is not ready");
        Phase="writing"; Regular(stage,false); ApplySecurity(); payload=new UTF8Encoding(false,true).GetBytes(json);
        uint written;
        if(!WriteFile(stage,payload,(uint)payload.Length,out written,IntPtr.Zero)) NativeFailure("WriteFile",Marshal.GetLastWin32Error());
        if(written!=payload.Length) Fail("Incomplete staged content");
        if(!FlushFileBuffers(stage)) NativeFailure("FlushFileBuffers",Marshal.GetLastWin32Error());
        ApplySecurity(); sealedContent=true; Phase="sealed";
    }
    string NamedIdentity(string path) {
        var handle=CreateFileW(path,0x20000,7,IntPtr.Zero,3,0x00200000,IntPtr.Zero);
        if(handle.IsInvalid) {
            int error=Marshal.GetLastWin32Error(); handle.Dispose();
            if(error==2) return null;
            throw new Win32Exception(error,"Observe named file");
        }
        HandlesOpened++;
        try { Regular(handle,false); return Identity(handle); } finally { Close(handle); }
    }
    public void ObservePublication() {
        try {
            string destination=NamedIdentity(Destination),temporary=NamedIdentity(Temporary);
            if(destination==StageIdentity && temporary==null) State="published";
            else if(!ApiSucceeded && destination==initialIdentity && temporary==StageIdentity) State="not_published";
            else State="indeterminate";
        } catch(Win32Exception error) { State=ApiSucceeded ? "published" : "indeterminate"; ObservationError=error.Message; }
        catch(InvalidOperationException error) { State=ApiSucceeded ? "published" : "indeterminate"; ObservationError=error.Message; }
    }
    public void Publish() {
        if(!sealedContent || Disposed || PublicationAttempted) Fail("Publication is not ready");
        Phase="prepublication";
        Regular(stage,false);
        for(int i=0;i<directories.Count;i++) {
            Regular(directories[i],true);
            Trusted(Security(directories[i]),Destination,directoryPaths[i]);
        }
        if(parentSecurity!=Normalized(Security(directories[directories.Count-1]))) Fail("Parent security changed");
        if(NamedIdentity(Destination)!=initialIdentity) Fail("Conflicting destination identity");
        ApplySecurity();
        byte[] name=Encoding.Unicode.GetBytes(Destination);
        int size=Math.Max(HeaderSize,NameOffset+name.Length+2);
        IntPtr buffer=Marshal.AllocHGlobal(size);
        try {
            Marshal.Copy(new byte[size],0,buffer,size);
            Marshal.WriteInt32(buffer,initialIdentity==null ? 0 : 1);
            Marshal.WriteIntPtr(buffer,RootOffset,IntPtr.Zero);
            Marshal.WriteInt32(buffer,LengthOffset,name.Length);
            Marshal.Copy(name,0,IntPtr.Add(buffer,NameOffset),name.Length);
            Phase="rename"; PublicationAttempted=true;
            bool success=SetFileInformationByHandle(stage,RenameClass,buffer,(uint)size);
            int error=success ? 0 : Marshal.GetLastWin32Error();
            ApiSucceeded=success; ObservePublication();
            if(!success) NativeFailure("SetFileInformationByHandle FileRenameInfo",error);
            if(State!="published" || ObservationError!=null) Fail("Publication identity cannot be verified");
            Phase="published";
        } finally { Marshal.FreeHGlobal(buffer); }
    }
    public void Verify() {
        if(State!="published" || Disposed) Fail("Published content is unavailable for verification");
        Phase="verification";
        PublishedSddl=Normalized(Security(stage));
        if(NamedIdentity(Destination)!=StageIdentity || PublishedSddl!=ExpectedSddl)
            Fail("Published identity/security verification failed");
        byte[] actual;
        using(var reader=new System.IO.FileStream(Destination,System.IO.FileMode.Open,System.IO.FileAccess.Read,
            System.IO.FileShare.ReadWrite|System.IO.FileShare.Delete))
        using(var bytes=new System.IO.MemoryStream()) { reader.CopyTo(bytes); actual=bytes.ToArray(); }
        if(Convert.ToBase64String(actual)!=Convert.ToBase64String(payload)) Fail("Published content verification failed");
        Phase="verified";
    }
    public void Dispose() {
        if(Disposed) return;
        Close(stage);
        try {
            if(ownsStage && System.IO.File.Exists(Temporary)) {
                if(NamedIdentity(Temporary)!=StageIdentity) Fail("Temporary ownership is indeterminate; cleanup refused");
                System.IO.File.Delete(Temporary);
                if(System.IO.File.Exists(Temporary)) Fail("Owned temporary remains");
            }
        } catch(Win32Exception error) { cleanupErrors.Add(error.Message); }
        catch(System.IO.IOException error) { cleanupErrors.Add(error.Message); }
        catch(UnauthorizedAccessException error) { cleanupErrors.Add(error.Message); }
        catch(InvalidOperationException error) { cleanupErrors.Add(error.Message); }
        Close(guard);
        foreach(var directory in directories) Close(directory);
        Disposed=true;
    }
}
'@

function Write-UacpJson {
    <#.SYNOPSIS Writes administrative evidence or control data atomically. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][object]$Value)
    if ($PSCmdlet.ShouldProcess($Path, 'Write JSON')) {
        $publicationRoot = $null
        $requiredOwner = $null
        $writerPhase = 'path_policy'
        $session = $null
        $failure = $null
        $cleanupErrors = @()
        try {
            $fullPath = [System.IO.Path]::GetFullPath($Path)
            foreach ($managedRoot in @($Script:InstallRoot, $Script:StateRoot)) {
                $candidateRoot = [System.IO.Path]::GetFullPath($managedRoot).TrimEnd('\')
                if ($fullPath.StartsWith($candidateRoot + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
                    $publicationRoot = $candidateRoot
                    $requiredOwner = 'S-1-5-32-544'
                    break
                }
            }
            if ($null -eq $publicationRoot) {
                $evidenceRoot = [System.IO.Path]::GetFullPath($EvidenceRoot).TrimEnd('\')
                if ($fullPath.StartsWith($evidenceRoot + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
                    $publicationRoot = $evidenceRoot
                }
            }
            if ($null -eq $publicationRoot) {
                throw 'JSON destination is outside the coordinator managed and evidence roots'
            }
            if ($null -eq ('UacpJsonPublication' -as [type])) {
                Add-Type -TypeDefinition $Script:NativeCode -ErrorAction Stop
            }

            $writerPhase = 'prepare'
            $session = New-Object UacpJsonPublication($publicationRoot, $fullPath)
            $json = $Value | ConvertTo-Json -Depth 30
            $session.Prepare($requiredOwner)
            $writerPhase = 'seal'
            $session.Seal($json)
            $writerPhase = 'publish'
            $session.Publish()
            $writerPhase = 'verify'
            $session.Verify()
        } catch {
            $failure = $_
        } finally {
            if ($null -ne $session) {
                try { $session.Dispose() }
                catch { $cleanupErrors += $_.Exception.Message }
                $cleanupErrors += @($session.CleanupErrors)
            }
        }

        $publicationState = if ($null -ne $session) { $session.State } else { 'not_published' }
        $publicationPhase = if ($null -ne $session) { $session.Phase } else { $writerPhase }
        $apiSucceeded = $null -ne $session -and $session.ApiSucceeded
        if ($null -ne $failure) {
            $message = 'Write-UacpJson failed; publication_state={0}; phase={1}; api_succeeded={2}: {3}' -f `
                $publicationState, $publicationPhase, $apiSucceeded, $failure.Exception.Message
            if ($cleanupErrors.Count -gt 0) {
                $message += '; cleanup_errors=' + ($cleanupErrors -join ' | ')
            }
            $exception = New-Object System.InvalidOperationException($message, $failure.Exception)
            $exception.Data['UacpPublicationState'] = $publicationState
            $exception.Data['UacpPublicationPhase'] = $publicationPhase
            $exception.Data['UacpPublicationApiSucceeded'] = $apiSucceeded
            $exception.Data['UacpPublicationCleanupErrors'] = @($cleanupErrors)
            throw $exception
        }
        if ($cleanupErrors.Count -gt 0) {
            $message = 'Write-UacpJson completed with publication_state={0}; phase={1}, but cleanup failed: {2}' -f `
                $publicationState, $publicationPhase, ($cleanupErrors -join ' | ')
            $exception = New-Object System.InvalidOperationException($message)
            $exception.Data['UacpPublicationState'] = $publicationState
            $exception.Data['UacpPublicationPhase'] = $publicationPhase
            $exception.Data['UacpPublicationApiSucceeded'] = $apiSucceeded
            $exception.Data['UacpPublicationCleanupErrors'] = @($cleanupErrors)
            throw $exception
        }
    }
}

function Save-UacpJournal {
    <#.SYNOPSIS Persists ownership before mutations and after confirmed creation. #>
    [CmdletBinding(SupportsShouldProcess)]
    param()
    Write-UacpJson -Path (Join-Path $EvidenceRoot 'creation-journal.json') -Value $Script:Journal
}

function Save-UacpFinalEvidence {
    <#.SYNOPSIS Independently retains final evidence without masking earlier failures. #>
    [CmdletBinding(SupportsShouldProcess)]
    param(
        [Parameter(Mandatory = $true)][hashtable]$Cleanup,
        [Parameter(Mandatory = $true)][string]$EvidenceRoot,
        [Parameter(Mandatory = $true)][string]$ReviewedSha
    )
    if (-not $PSCmdlet.ShouldProcess($EvidenceRoot, 'Retain final administrative evidence')) { return }
    try { Save-UacpJournal }
    catch {
        $message = 'Final journal retention failed: ' + $_.Exception.Message
        $Script:Journal.errors += $message; $Cleanup.errors += $message
        Write-Warning -Message $message -WarningAction Continue
    }
    $cleanupProof = $null
    try {
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'cleanup.json') -Value $Cleanup
        $cleanupProof = @{ kind = 'cleanup'; path = 'cleanup.json';
            sha256 = (Get-FileHash -LiteralPath (Join-Path $EvidenceRoot 'cleanup.json') -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() }
    } catch {
        $message = 'Cleanup evidence retention failed: ' + $_.Exception.Message
        $Script:Journal.errors += $message; $Cleanup.errors += $message
        Write-Warning -Message $message -WarningAction Continue
    }
    foreach ($id in @('C01-services', 'C02-processes', 'C03-resources')) {
        if ($Script:Rows.ContainsKey($id)) {
            $row = $Script:Rows[$id]; $row.expected_sid = $Script:Identities['coordinator']; $row.observed_sid = $row.expected_sid
            $clean = if ($id -eq 'C01-services') { $Cleanup.service_errors.Count -eq 0 }
                     elseif ($id -eq 'C02-processes') { $Cleanup.process_errors.Count -eq 0 -and -not $Script:ForcedTermination }
                     else { $Cleanup.resource_errors.Count -eq 0 }
            $row.outcome = if ($clean -and $null -ne $cleanupProof) { 'pass' } else { 'fail' }
            $row.evidence = @()
            if ($null -ne $cleanupProof) { $row.evidence = @($cleanupProof) }
        }
    }
    try {
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'observations.json') -Value @{
            sha = $ReviewedSha; baseline = $Script:HistoricalBaseline;
            approved_source_revision = $Script:ApprovedSourceRevision;
            tested_checkout_sha = $ReviewedSha;
            source_contract = $Script:SourceContract;
            execution_kind = 'native'; fixture_result = $FixtureResult;
            identities = $Script:Identities; assertions = @($Script:Rows.Values);
            production_checkpoint_passed = $Script:ProductionPassed; journal_errors = $Script:Journal.errors;
            setup_diagnostic = $Script:SetupDiagnostic
        }
    } catch {
        $message = 'Observation evidence retention failed: ' + $_.Exception.Message
        $Script:Journal.errors += $message; $Cleanup.errors += $message
        Write-Warning -Message $message -WarningAction Continue
    }
}

function Copy-UacpInitialSubmissionDiagnostic {
    <#.SYNOPSIS Retains and checks a bounded, payload-free Authority diagnostic snapshot. #>
    [CmdletBinding(SupportsShouldProcess)]
    param(
        [Parameter(Mandatory = $true)][string]$StateRoot,
        [Parameter(Mandatory = $true)][string]$EvidenceRoot,
        [Parameter(Mandatory = $true)][ValidateSet('before-stop', 'after-stop')][string]$Phase
    )
    $result = @{ phase = $Phase; status = 'incomplete'; retained = $null; errors = @(); events = 0 }
    $source = Join-Path $StateRoot 'authority-initial-submission-diagnostic.jsonl'
    $name = 'initial-submission-' + $Phase + '.jsonl'
    $destination = Join-Path $EvidenceRoot $name
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
        $result.errors += 'Diagnostic source is missing'
        return $result
    }
    if (-not $PSCmdlet.ShouldProcess($destination, 'Retain initial submission diagnostic')) {
        $result.errors += 'Diagnostic retention was not authorized'
        return $result
    }
    try {
        Copy-Item -LiteralPath $source -Destination $destination -ErrorAction Stop
        $result.retained = $name
        $records = @(Get-Content -LiteralPath $destination -ErrorAction Stop | ForEach-Object {
            $_ | ConvertFrom-Json -ErrorAction Stop
        })
        $result.events = $records.Count
        $events = @($records | ForEach-Object { Get-UacpObjectProperty -Object $_ -Name 'event' })
        $channels = @($records | ForEach-Object {
            Get-UacpObjectProperty -Object $_ -Name 'channel' -Default $null
        } | Where-Object { $null -ne $_ } | Select-Object -Unique)
        $closed = @($records | Where-Object { (Get-UacpObjectProperty -Object $_ -Name 'event') -eq 'diagnostic_closed' })
        if ($events -notcontains 'diagnostic_started') { $result.errors += 'Diagnostic start is missing' }
        if ($events -notcontains 'capture_stopped') { $result.errors += 'Capture stop is unconfirmed' }
        if ($events -notcontains 'shutdown_requested') { $result.errors += 'Shutdown snapshot is missing' }
        if ($Phase -eq 'after-stop') {
            foreach ($channel in @('submission', 'reviewer', 'validator')) {
                if ($channels -notcontains $channel) {
                    $result.errors += "Diagnostic channel $channel is unconfirmed"
                }
            }
        }
        if ($events -contains 'marker_error') { $result.errors += 'Capture marker could not be inspected' }
        if ($closed.Count -ne 1 -or $events[-1] -ne 'diagnostic_closed') {
            $result.errors += 'Diagnostic termination is unconfirmed'
        } elseif ((Get-UacpObjectProperty -Object $closed[0] -Name 'dropped' -Default -1) -ne 0) {
            $result.errors += 'Diagnostic records were dropped or drop count is unavailable'
        }
        foreach ($record in @($records | Where-Object { (Get-UacpObjectProperty -Object $_ -Name 'event') -eq 'shutdown_requested' })) {
            if (Get-UacpObjectProperty -Object $record -Name 'threads_truncated' -Default $true) {
                $result.errors += 'Shutdown thread snapshot was truncated'
            }
            foreach ($thread in @(Get-UacpObjectProperty -Object $record -Name 'threads' -Default @())) {
                if (Get-UacpObjectProperty -Object $thread -Name 'stack_truncated' -Default $true) {
                    $result.errors += 'Shutdown stack snapshot was truncated'
                }
            }
        }
        if ($result.errors.Count -eq 0) { $result.status = 'complete' }
    } catch {
        $result.errors += 'Diagnostic copy or parsing failed: ' + $_.Exception.Message
    }
    return $result
}

function Invoke-UacpPython {
    <#.SYNOPSIS Runs an explicit interpreter and fails on nonzero exit. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$Interpreter, [Parameter(Mandatory = $true)][string[]]$Arguments)
    $output = & $Interpreter @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit $LASTEXITCODE" }
    return $output
}

function Set-UacpProtection {
    <#.SYNOPSIS Protects only an owned test path; never modifies ancestors. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][string]$Sddl)
    if ($PSCmdlet.ShouldProcess($Path, 'Set protected owner and DACL')) {
        $acl = Get-Acl -LiteralPath $Path -ErrorAction Stop
        $acl.SetSecurityDescriptorSddlForm($Sddl)
        Set-Acl -LiteralPath $Path -AclObject $acl -ErrorAction Stop
    }
}

function Test-UacpExecutionAdmission {
    <#.SYNOPSIS Checks execution context and evidence location without creating files or changing ACLs. #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ReviewedSha,
        [Parameter(Mandatory = $true)][string]$EvidenceRoot
    )

    if (-not $AuthorizeRunnerProvisioning -or $WhatIfPreference -or
        $env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
        $env:RUNNER_OS -ne 'Windows' -or $env:GITHUB_EVENT_NAME -ne 'workflow_dispatch' -or
        $env:GITHUB_REPOSITORY -ne 'Alan-VZ/universal-agent-control-plane' -or
        $env:GITHUB_REF -ne 'refs/heads/review/lifecycle-authority-containment' -or
        $ReviewedSha -cnotmatch '^[0-9a-f]{40}$' -or $ReviewedSha -cne $env:GITHUB_SHA) {
        throw 'Evidence admission refused: invalid disposable-runner execution context'
    }

    $runnerTemp = $env:RUNNER_TEMP
    if ([string]::IsNullOrWhiteSpace($runnerTemp)) {
        throw 'Evidence admission refused: RUNNER_TEMP is unavailable'
    }
    $runnerTemp = [System.IO.Path]::GetFullPath($runnerTemp).TrimEnd('\')
    $fullPath = [System.IO.Path]::GetFullPath($EvidenceRoot).TrimEnd('\')
    $expected = [System.IO.Path]::GetFullPath((Join-Path $runnerTemp 'uacp-acceptance-evidence')).TrimEnd('\')
    if ($fullPath -cne $expected) {
        throw "Evidence admission refused unsafe caller-supplied location: $fullPath"
    }
    if ($fullPath -eq [System.IO.Path]::GetPathRoot($fullPath).TrimEnd('\') -or
        $fullPath.StartsWith('\\', [System.StringComparison]::Ordinal)) {
        throw 'Evidence admission refused a root or UNC location'
    }
    if (-not (Test-Path -LiteralPath $runnerTemp -PathType Container)) {
        throw "Evidence admission refused absent runner temp: $runnerTemp"
    }
    if (Test-Path -LiteralPath $fullPath) {
        throw "Evidence admission refused pre-existing location: $fullPath"
    }
    $ancestor = [System.IO.Path]::GetDirectoryName($fullPath)
    while ($ancestor -and $ancestor -ne [System.IO.Path]::GetPathRoot($ancestor).TrimEnd('\')) {
        if (Test-Path -LiteralPath $ancestor) {
            $item = Get-Item -LiteralPath $ancestor -Force -ErrorAction Stop
            if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                throw "Evidence admission refused reparse-point ancestor: $ancestor"
            }
        }
        $ancestor = [System.IO.Path]::GetDirectoryName($ancestor)
    }
    $Script:AdmissionPassed = $true
}

function Initialize-UacpEvidenceRoot {
    <#.SYNOPSIS Creates and protects only the fixed task-owned evidence directory; never adopts or repairs another location. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Path)

    $runnerTemp = $env:RUNNER_TEMP
    if ([string]::IsNullOrWhiteSpace($runnerTemp)) { throw 'Evidence initialization failed: RUNNER_TEMP is unavailable' }
    $runnerTemp = [System.IO.Path]::GetFullPath($runnerTemp).TrimEnd('\')
    $fullPath = [System.IO.Path]::GetFullPath($Path).TrimEnd('\')
    $expected = [System.IO.Path]::GetFullPath((Join-Path $runnerTemp 'uacp-acceptance-evidence')).TrimEnd('\')
    if ($fullPath -cne $expected) { throw "Evidence initialization refused unsafe caller-supplied location: $fullPath" }
    if ($fullPath -eq [System.IO.Path]::GetPathRoot($fullPath).TrimEnd('\') -or
        $fullPath.StartsWith('\\', [System.StringComparison]::Ordinal)) {
        throw 'Evidence initialization refused a root or UNC location'
    }
    if (-not (Test-Path -LiteralPath $runnerTemp -PathType Container)) {
        throw "Evidence initialization failed: runner temp is absent: $runnerTemp"
    }
    if (Test-Path -LiteralPath $fullPath) { throw "Evidence initialization refused pre-existing location: $fullPath" }

    $ancestor = $fullPath
    while ($ancestor -and $ancestor -ne [System.IO.Path]::GetPathRoot($ancestor).TrimEnd('\')) {
        $ancestor = [System.IO.Path]::GetDirectoryName($ancestor)
        if ($ancestor -and (Test-Path -LiteralPath $ancestor)) {
            $item = Get-Item -LiteralPath $ancestor -Force -ErrorAction Stop
            if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                throw "Evidence initialization refused reparse-point ancestor: $ancestor"
            }
        }
    }

    if (-not $PSCmdlet.ShouldProcess($fullPath, 'Create task-owned protected evidence directory')) { return }
    New-Item -ItemType Directory -Path $fullPath -ErrorAction Stop | Out-Null
    try {
        Set-UacpProtection -Path $fullPath -Sddl 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
        $acl = Get-Acl -LiteralPath $fullPath -ErrorAction Stop
        $owner = $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
        if ($owner -ne 'S-1-5-32-544' -or -not $acl.AreAccessRulesProtected) {
            throw "Evidence initialization protection verification failed: owner=$owner protected=$($acl.AreAccessRulesProtected)"
        }
        $Script:EvidenceInitialized = $true
    } catch {
        if (Test-Path -LiteralPath $fullPath) {
            try { Remove-Item -LiteralPath $fullPath -Recurse -Force -ErrorAction Stop } catch {}
        }
        throw
    }
}

function New-UacpOwnedDirectory {
    <#.SYNOPSIS Creates an absent directory with recorded ownership. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Path)
    if (Test-Path -LiteralPath $Path) { throw "Refusing pre-existing test location: $Path" }
    if ($PSCmdlet.ShouldProcess($Path, 'Create owned directory')) {
        $entry = @{ path = $Path; created = $false }
        $Script:Journal.roots += $entry; Save-UacpJournal
        New-Item -ItemType Directory -Path $Path -ErrorAction Stop | Out-Null
        $entry.created = $true; Save-UacpJournal
        Set-UacpProtection -Path $Path -Sddl 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
    }
}

function New-UacpCredential {
    <#.SYNOPSIS Generates a non-personal ephemeral standard-account credential. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Role)
    $initial = if ($Role -eq 'reviewer_other') { 'b' } else { $Role.Substring(0, 1) }
    $name = 'ua' + $initial + $Script:Nonce
    if (Get-LocalUser -Name $name -ErrorAction SilentlyContinue) { throw 'Generated account already exists' }
    $password = New-Object System.Security.SecureString
    foreach ($character in 'Aa9!'.ToCharArray()) { $password.AppendChar($character) }
    $bytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $random.GetBytes($bytes)
        foreach ($byte in $bytes) { $password.AppendChar([char](33 + ($byte % 90))) }
    } finally { $random.Dispose(); [Array]::Clear($bytes, 0, $bytes.Length) }
    $password.MakeReadOnly()
    if ($PSCmdlet.ShouldProcess($name, 'Create disabled standard account')) {
        $entry = @{ name = $name; role = $Role; sid = ''; created = $false }
        $Script:Journal.users += $entry; Save-UacpJournal
        $user = New-LocalUser -Name $name -Password $password -Disabled -AccountNeverExpires -ErrorAction Stop
        $entry.sid = $user.SID.Value; $entry.created = $true; Save-UacpJournal
        Add-LocalGroupMember -SID ([System.Security.Principal.SecurityIdentifier]'S-1-5-32-545') -Member $name -ErrorAction Stop
        $Script:Identities[$Role] = $entry.sid
        $Script:Credentials[$Role] = New-Object System.Management.Automation.PSCredential($name, $password)
    }
}

function Get-UacpIntegrityHash {
    <#.SYNOPSIS Reads a stable, complete file digest without denying existing SQLite handles. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$LiteralPath)
    $hashes = @()
    try {
        for ($pass = 0; $pass -lt 2; $pass++) {
            $stream = [System.IO.File]::Open(
                $LiteralPath, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read,
                [System.IO.FileShare]::ReadWrite)
            try {
                $length = $stream.Length
                $algorithm = [System.Security.Cryptography.SHA256]::Create()
                try {
                    if ($length -eq 0) {
                        $digest = $algorithm.ComputeHash([byte[]]@())
                    } else {
                        $mapping = [System.IO.MemoryMappedFiles.MemoryMappedFile]::CreateFromFile(
                            $stream, [System.Management.Automation.Language.NullString]::Value, 0,
                            [System.IO.MemoryMappedFiles.MemoryMappedFileAccess]::Read,
                            [System.IO.HandleInheritability]::None, $true)
                        try {
                            $view = $mapping.CreateViewStream(
                                0, $length, [System.IO.MemoryMappedFiles.MemoryMappedFileAccess]::Read)
                            try { $digest = $algorithm.ComputeHash($view) }
                            finally { $view.Dispose() }
                        } finally { $mapping.Dispose() }
                    }
                    if ($stream.Length -ne $length) { throw 'File length changed during integrity capture' }
                    $hashes += [BitConverter]::ToString($digest).Replace('-', '')
                } finally { $algorithm.Dispose() }
            } finally { $stream.Dispose() }
        }
        if ($hashes[0] -cne $hashes[1]) { throw 'File changed during integrity capture' }
        return [PSCustomObject]@{ Algorithm = 'SHA256'; Hash = $hashes[0]; Path = $LiteralPath }
    } catch {
        throw [System.IO.IOException]::new(
            "Integrity capture failed for '$LiteralPath': $($_.Exception.Message)", $_.Exception)
    }
}

function Add-UacpObservation {
    <#.SYNOPSIS Records an assertion only with independently bound identity and retained proof. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Id, [Parameter(Mandatory = $true)][bool]$Passed,
          [Parameter(Mandatory = $true)][hashtable]$Proof)
    $row = $Script:Rows[$Id]
    $row.expected_sid = $Script:Identities[$row.role]
    $row.observed_sid = if ($Proof.ContainsKey('token')) { $Proof.token.sid } else { $Script:Identities['coordinator'] }
    $references = @()
    foreach ($kind in $Proof.Keys) {
        $file = $Id + '-' + $kind + '.json'
        Write-UacpJson -Path (Join-Path $EvidenceRoot $file) -Value $Proof[$kind]
        $references += @{ kind = $kind; path = $file; sha256 = (Get-FileHash -LiteralPath (Join-Path $EvidenceRoot $file) -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
    $row.evidence = $references
    $row.outcome = if ($Passed) { 'pass' } else { 'fail' }
    if (-not $Passed) { throw "Mandatory assertion failed: $Id" }
}

function Resolve-UacpFailureAttribution {
    <#.SYNOPSIS Preserves completed assertions and blocks dependent unexecuted assertions. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Rows, [string]$ActiveAssertion,
          [Parameter(Mandatory = $true)][string]$Message, [bool]$Authorized)
    if ($Rows.ContainsKey($ActiveAssertion) -and $Rows[$ActiveAssertion].outcome -eq 'not executed') {
        $blocked = $Message -match 'blocked|[Hh]arness|[Cc]ontrolled.*coordination|remaining.*budget|winerror=(1314|1385)' -or -not $Authorized
        $Rows[$ActiveAssertion].outcome = if ($blocked) { 'blocked' } else { 'fail' }
    }
    foreach ($row in $Rows.Values) { if ($row.outcome -eq 'not executed') { $row.outcome = 'blocked' } }
}

function Start-UacpProbe {
    <#.SYNOPSIS Starts a protected helper suspended with no inherited handles or caller environment. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Role, [Parameter(Mandatory = $true)][hashtable]$Plan)
    if ($Role -in @('validator', 'authority')) { throw 'Service identity probes must run in the corresponding service host' }
    $id = [Guid]::NewGuid().ToString('N')
    $planPath = Join-Path $Script:PlanRoot ($id + '.json')
    $scratch = Join-Path $Script:ScratchRoot $Role
    $outputPath = Join-Path $scratch ($id + '.json')
    Write-UacpJson -Path $planPath -Value $Plan
    $arguments = '-I -B "' + (Join-Path $Script:HelperRoot 'native_probe.py') + '" --plan "' + $planPath + '" --output "' + $outputPath + '"'
    $environment = @('SystemRoot=' + $env:SystemRoot, 'WINDIR=' + $env:SystemRoot,
                     'SystemDrive=' + $env:SystemDrive, 'TEMP=' + $scratch, 'TMP=' + $scratch,
                     'PATH=' + (Split-Path $Script:Python -Parent) + ';' + (Join-Path $env:SystemRoot 'System32'))
    if (-not $PSCmdlet.ShouldProcess($Role, 'Launch verified standard-identity probe')) { throw 'Probe launch was not authorized' }
    $Script:Journal.processes += @{ request = $id; role = $Role; launched = $false }; Save-UacpJournal
    $child = $null
    try {
        $credential = $Script:Credentials[$Role]
        $buffer = [System.Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($credential.Password)
        try {
            if ($FourCaseReproduction) {
                $child = [UacpAcceptanceNative]::Credential(
                    $credential.UserName, $Script:Identities[$Role],
                    $buffer, $Script:Python, $arguments, $scratch, $environment, $false)
            } else {
                $child = [UacpAcceptanceNative]::Credential(
                    $credential.UserName, $Script:Identities[$Role],
                    $buffer, $Script:Python, $arguments, $scratch, $environment)
            }
        } finally {
            [System.Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($buffer)
        }
        $Script:Launches.Add($child)
        $Script:Journal.processes[-1].pid = $child.pid
        $child.VerifyAndResume($Script:Identities[$Role])
        $Script:Journal.processes[-1].launched = $true
        Save-UacpJournal
        return @{ child = $child; output = $outputPath; role = $Role }
    } catch {
        $exception = $_.Exception
        $launchFailure = $null
        $candidate = $exception
        while ($candidate) {
            if ($candidate -is [UacpAcceptanceNative+ChildLaunchException]) {
                $launchFailure = $candidate
                break
            }
            $candidate = $candidate.InnerException
        }
        $original = if ($launchFailure) { $launchFailure.original } else { $exception }
        $cause = $original
        while ($cause.InnerException) { $cause = $cause.InnerException }
        $winerror = if ($cause -is [System.ComponentModel.Win32Exception]) {
            $cause.NativeErrorCode
        } else {
            $null
        }
        if ($launchFailure -and $launchFailure.child) {
            $child = $launchFailure.child
            if (-not $Script:Launches.Contains($child)) { $Script:Launches.Add($child) }
        }
        if ($child) {
            $child.MarkLaunchFailed()
            $Script:Journal.processes[-1].pid = $child.pid
            $Script:Journal.processes[-1].cleanup = $child.CleanupState
        }
        $cleanupErrors = @()
        if ($launchFailure) { $cleanupErrors = @($launchFailure.CleanupErrors) }
        $Script:Journal.processes[-1].launch_error = @{
            role = $Role; message = $original.Message; winerror = $winerror;
            cleanup_errors = $cleanupErrors; exception_type = $original.GetType().FullName
        }
        $message = 'Probe launch failed for role ' + $Role + ': ' + $original.Message
        if ($cleanupErrors.Count -gt 0) {
            $message += '; cleanup errors: ' + ($cleanupErrors -join '; ')
        }
        $Script:Journal.errors += $message
        try { Save-UacpJournal }
        catch { $Script:Journal.errors += 'Probe launch journal retention failed: ' + $_.Exception.Message }
        throw
    }
}

function Receive-UacpProbe {
    <#.SYNOPSIS Collects a bounded probe result and checks it against the parent's token query. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Probe)
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    $data = $null
    $lastReceiptError = $null
    do {
        if (Test-Path -LiteralPath $Probe.output -PathType Leaf) {
            try {
                $candidate = Get-Content -LiteralPath $Probe.output -Raw -ErrorAction Stop
                $parsed = $candidate | ConvertFrom-Json -ErrorAction Stop
                if ($null -ne $parsed) {
                    $data = $parsed
                    break
                }
                $lastReceiptError = 'Receipt is empty'
            } catch {
                $lastReceiptError = $_.Exception.Message
            }
        }
        Start-Sleep -Milliseconds 25
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($null -eq $data) {
        $detail = if ($lastReceiptError) { ': ' + $lastReceiptError } else { '' }
        throw 'Native probe did not publish a complete result within deadline' + $detail
    }
    if ($data.token.sid -ne $Probe.child.token.sid -or $data.token.pid -ne $Probe.child.pid) { throw 'Probe identity receipt mismatch' }
    if (-not $data.result.passed) { throw ('Native probe failed: ' + ($data | ConvertTo-Json -Depth 12)) }
    $exitCode = $Probe.child.Wait(30000)
    if ($exitCode -ne 0) { throw ('Native probe failed: ' + ($data | ConvertTo-Json -Depth 12)) }
    return @{ data = $data.result; token = $Probe.child.token }
}

function Invoke-UacpProbe {
    <#.SYNOPSIS Performs one native probe without application-operation retries. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Role, [Parameter(Mandatory = $true)][hashtable]$Plan)
    if ($Role -eq 'validator') { return Invoke-UacpValidatorHostProbe -Plan $Plan }
    return Receive-UacpProbe -Probe (Start-UacpProbe -Role $Role -Plan $Plan)
}

function Get-UacpServiceTokenFingerprint {
    <#.SYNOPSIS Compares stable token groups and privilege attributes across service logons. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][object]$Token)
    $groups = @()
    for ($index = 0; $index -lt $Token.groups.Count; $index++) {
        if ($Token.groups[$index] -notmatch '^S-1-5-5-\d+-\d+$') {
            $groups += $Token.groups[$index] + '=' + $Token.groupAttributes[$index]
        }
    }
    return @{ sid = $Token.sid; groups = @($groups | Sort-Object); privileges = @($Token.privilegeStates | Sort-Object) }
}

function Assert-UacpServiceTokenEquivalent {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][object]$Expected, [Parameter(Mandatory = $true)][object]$Actual)
    $before = Get-UacpServiceTokenFingerprint -Token $Expected
    $after = Get-UacpServiceTokenFingerprint -Token $Actual
    if (($before | ConvertTo-Json -Compress -Depth 5) -cne ($after | ConvertTo-Json -Compress -Depth 5)) {
        throw 'Service fixture token differs from the original production service token'
    }
}

function Invoke-UacpValidatorHostProbe {
    <#.SYNOPSIS Runs a bounded probe inside the verified Validator service host. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Plan)
    $caseId = [Guid]::NewGuid().ToString('N')
    $request = @{} + $Plan
    $request.case_id = $caseId
    Write-UacpJson -Path $Script:ValidatorControl -Value $request
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath $Script:ValidatorOutput) {
            $receipt = Get-Content -LiteralPath $Script:ValidatorOutput -Raw -ErrorAction Stop | ConvertFrom-Json
            if ($receipt.case_id -eq $caseId) {
                if ($null -ne $receipt.PSObject.Properties['error']) {
                    throw ('Validator service probe failed: ' + ($receipt.error | ConvertTo-Json -Compress))
                }
                $state = [UacpAcceptanceNative]::State('UACPValidator')
                if ($state.pid -eq 0 -or $state.pid -ne $receipt.token.pid) { throw 'Validator probe process identity mismatch' }
                $token = [UacpAcceptanceNative]::Observe([int]$state.pid)
                if ($receipt.token.sid -ne $token.sid -or $token.sid -ne $Script:Identities.validator) {
                    throw 'Validator probe token identity mismatch'
                }
                Assert-UacpServiceTokenEquivalent -Expected $Script:ProductionValidatorToken -Actual $token
                if (-not $receipt.result.passed) { throw ('Validator service probe failed: ' + ($receipt.result | ConvertTo-Json -Depth 12 -Compress)) }
                return @{ token = $token; data = $receipt.result }
            }
        }
        Start-Sleep -Milliseconds 100
    }
    throw 'Validator service probe did not complete within deadline'
}

function Invoke-UacpClientAccessDiagnostic {
    <#.SYNOPSIS Runs four bounded no-request opens and retains the complete sequence state. #>
    [CmdletBinding()]
    param(
        [scriptblock]$GetAuthorityState = {
            [UacpAcceptanceNative]::State('UACPAuthority')
        },
        [scriptblock]$InvokeProbe = {
            Invoke-UacpProbe -Role consumer -Plan @{
                action = 'client_access_diagnostic'
                expected_sid = $Script:Identities.consumer
            }
        },
        [scriptblock]$WriteEvidence = {
            param([Parameter(Mandatory = $true)][object]$Value)
            Write-UacpJson -Path (Join-Path $EvidenceRoot 'pipe-access-matrix.json') -Value $Value
        }
    )
    $before = & $GetAuthorityState
    $probe = & $InvokeProbe
    $after = & $GetAuthorityState
    $diagnostic = $probe.data.diagnostic
    $serviceContextMatches = (
        [int]$before.pid -ne 0 -and
        [int]$before.pid -eq [int]$after.pid -and
        [int]$before.state -eq 4 -and
        [int]$after.state -eq 4
    )
    $consumerTokenMatches = $probe.token.sid -ceq $Script:Identities.consumer
    $sequenceValid = [bool](Get-UacpObjectProperty -Object $diagnostic `
        -Name 'sequence_valid' -Default $false)
    $invalidationReason = $null
    if (-not $consumerTokenMatches) {
        $invalidationReason = 'consumer token did not match expected identity'
    } elseif (-not $serviceContextMatches) {
        $invalidationReason = 'Authority service PID/state changed or service was not running'
    } else {
        $invalidationReason = Get-UacpObjectProperty -Object $diagnostic `
            -Name 'invalidated_reason' -Default $null
    }
    $matrixValid = $sequenceValid -and $serviceContextMatches -and $consumerTokenMatches
    $globalContextValid = $serviceContextMatches -and $consumerTokenMatches
    $attempts = @()
    foreach ($attempt in @($diagnostic.attempts)) {
        $attemptValid = [bool](Get-UacpObjectProperty -Object $attempt `
            -Name 'sequence_valid' -Default $false)
        $attemptReason = Get-UacpObjectProperty -Object $attempt `
            -Name 'inconclusive_reason' -Default $null
        if (-not $globalContextValid) {
            $attemptValid = $false
            $attemptReason = $invalidationReason
        }
        $attempts += [ordered]@{
            sequence = Get-UacpObjectProperty -Object $attempt -Name 'sequence'
            desired_access = Get-UacpObjectProperty -Object $attempt -Name 'desired_access'
            pipe_name = Get-UacpObjectProperty -Object $attempt -Name 'pipe_name'
            share_mode = Get-UacpObjectProperty -Object $attempt -Name 'share_mode'
            security_attributes = Get-UacpObjectProperty -Object $attempt -Name 'security_attributes'
            creation_disposition = Get-UacpObjectProperty -Object $attempt -Name 'creation_disposition'
            flags = Get-UacpObjectProperty -Object $attempt -Name 'flags'
            template_handle = Get-UacpObjectProperty -Object $attempt -Name 'template_handle'
            expected_sid = Get-UacpObjectProperty -Object $attempt -Name 'expected_sid'
            observed_sid = Get-UacpObjectProperty -Object $attempt -Name 'observed_sid'
            identity_matches = Get-UacpObjectProperty -Object $attempt -Name 'identity_matches' -Default $false
            createfile = Get-UacpObjectProperty -Object $attempt -Name 'createfile'
            close = Get-UacpObjectProperty -Object $attempt -Name 'close'
            listener_before = Get-UacpObjectProperty -Object $attempt -Name 'listener_before'
            listener_after = Get-UacpObjectProperty -Object $attempt -Name 'listener_after'
            access_result = Get-UacpObjectProperty -Object $attempt -Name 'access_result'
            sequence_valid = $attemptValid
            inconclusive = -not $attemptValid
            inconclusive_reason = $attemptReason
            bytes_sent = Get-UacpObjectProperty -Object $attempt -Name 'bytes_sent' -Default 0
        }
    }
    $matrix = [ordered]@{
        pipe_name = Get-UacpObjectProperty -Object $diagnostic -Name 'pipe_name'
        expected_sid = Get-UacpObjectProperty -Object $diagnostic -Name 'expected_sid'
        observed_sid = Get-UacpObjectProperty -Object $diagnostic -Name 'observed_sid'
        identity_matches = Get-UacpObjectProperty -Object $diagnostic -Name 'identity_matches' -Default $false
        masks = @(Get-UacpObjectProperty -Object $diagnostic -Name 'masks' -Default @())
        sequence_valid = $matrixValid
        invalidated_reason = $invalidationReason
        attempts = $attempts
        bytes_sent = Get-UacpObjectProperty -Object $diagnostic -Name 'bytes_sent' -Default 0
        service_pid_before = [int]$before.pid
        service_pid_after = [int]$after.pid
        service_state_before = [int]$before.state
        service_state_after = [int]$after.state
        service_context_matches = $serviceContextMatches
        consumer_token_sid = $probe.token.sid
        consumer_token_matches = $consumerTokenMatches
        acceptance_substitution = $false
    }
    try {
        & $WriteEvidence $matrix
    } catch {
        $original = if ($invalidationReason) {
            [string]$invalidationReason
        } elseif (-not $matrixValid) {
            'diagnostic sequence invalidated without a detailed reason'
        } else {
            'diagnostic completed without sequence invalidation'
        }
        throw (
            'Client-access diagnostic evidence retention failed: ' +
            $_.Exception.Message + '; original: ' + $original
        )
    }
    if (-not $matrixValid) {
        throw 'Client-access diagnostic sequence is inconclusive: ' + $invalidationReason
    }
    return @{ matrix = $matrix; token = $probe.token }
}

function Capture-UacpStartupQueryEvidence {
    <#.SYNOPSIS Retains Authority startup query evidence even when no live process remains. #>
    param([Parameter(Mandatory = $true)][string]$OriginalError)
    $Script:SetupDiagnostic.phase = 'authority_service_owned_query_setup'
    $Script:SetupDiagnostic.original_error = $OriginalError
    $source = Join-Path $Script:StateRoot 'authority-query-setup.json'
    $retained = Join-Path $EvidenceRoot 'authority-query-setup.json'
    $serviceEvidence = $null
    if (Test-Path -LiteralPath $source) {
        try {
            Copy-Item -LiteralPath $source -Destination $retained -Force -ErrorAction Stop
            $serviceEvidence = Get-Content -LiteralPath $source -Raw -ErrorAction Stop |
                ConvertFrom-Json -ErrorAction Stop
        } catch {
            $serviceEvidence = @{
                status = 'unavailable'
                error = 'Startup query evidence retention failed: ' + $_.Exception.Message
            }
        }
    } else {
        $serviceEvidence = @{
            status = 'unavailable'
            error = 'Authority startup query evidence file was not retained'
        }
    }
    $Script:SetupDiagnostic.service_setup_evidence = $serviceEvidence
    try {
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'query-permissions.json') -Value $Script:SetupDiagnostic
    } catch {
        $Script:SetupDiagnostic.diagnostic_evidence_error = $_.Exception.Message
        $Script:Journal.errors += 'Setup diagnostic evidence retention failed: ' + $_.Exception.Message
    }
}

function Capture-UacpPipeSecurityEvidence {
    <#.SYNOPSIS Retains owned-handle pipe DACL and mandatory-label observations separately. #>
    [CmdletBinding()]
    param([AllowNull()][string]$OriginalError = $null)
    $summary = @{
        phase = 'authority_pipe_security_observation'
        original_error = $OriginalError
        channels = @()
        errors = @()
    }
    foreach ($channel in @('submission')) {
        $name = 'authority-pipe-' + $channel + '-security.json'
        $source = Join-Path $Script:StateRoot $name
        $retained = Join-Path $EvidenceRoot $name
        $entry = @{
            channel = $channel
            source = $source
            retained = $retained
            status = 'unavailable'
            error = $null
        }
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
            $entry.error = 'Authority pipe security evidence was not retained: ' + $name
            $summary.errors += $entry.error
        } else {
            try {
                Copy-Item -LiteralPath $source -Destination $retained -Force -ErrorAction Stop
                $entry.status = 'retained'
            } catch {
                $entry.status = 'retention_failed'
                $entry.error = 'Authority pipe security evidence retention failed for ' +
                    $channel + ': ' + $_.Exception.Message
                $summary.errors += $entry.error
            }
        }
        $summary.channels += $entry
    }
    try {
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'authority-pipe-security.json') -Value $summary
    } catch {
        $summary.errors += 'Authority pipe security summary retention failed: ' +
            $_.Exception.Message
    }
    return $summary
}

function Get-UacpObjectProperty {
    <#.SYNOPSIS Returns an optional object property without strict-mode property exceptions. #>
    param([AllowNull()][object]$Object, [Parameter(Mandatory = $true)][string]$Name, [AllowNull()][object]$Default = $null)
    if ($null -eq $Object) { return $Default }
    $property = $Object.PSObject.Properties[$Name]
    if ($null -eq $property) { return $Default }
    return $property.Value
}

function Assert-UacpTraceReceipt {
    <#.SYNOPSIS Requires the controlled Authority's successful trace shutdown. #>
    param([object]$Receipt, [long]$ExpectedPid)
    if ($ExpectedPid -le 0 -or ($Receipt.pid -isnot [long] -and $Receipt.pid -isnot [int]) -or
        $Receipt.pid -ne $ExpectedPid -or $Receipt.complete -isnot [bool] -or -not $Receipt.complete -or
        $Receipt.errors -isnot [PSCustomObject] -or @($Receipt.errors.PSObject.Properties).Count -ne 0) {
        throw 'Incomplete or mismatched controlled trace receipt'
    }
}

function Copy-UacpControlledTraceEvidence {
    <#.SYNOPSIS Retains each controlled trace artifact independently after service shutdown. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$TracePath,
          [Parameter(Mandatory = $true)][string]$EvidenceRoot,
          [long]$ExpectedPid)
    $statusSource = [IO.Path]::ChangeExtension($TracePath, 'status.json')
    $result = [ordered]@{
        complete = $true; trace_path = $TracePath; status_path = $statusSource;
        trace_retained = $false; acl_retained = $false; status_retained = $false;
        errors = @()
    }
    try {
        Copy-Item -LiteralPath $TracePath -Destination (Join-Path $EvidenceRoot 'controlled-trace.jsonl') -ErrorAction Stop
        $result.trace_retained = $true
    } catch {
        $result.complete = $false
        $result.errors += 'Controlled trace copy failed: ' + $_.Exception.Message
    }
    try {
        $traceAcl = Get-Acl -LiteralPath $TracePath -ErrorAction Stop
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'controlled-trace-acl.json') -Value @{
            phase = 'after-stop-attempt'; sddl = $traceAcl.Sddl
        }
        $result.acl_retained = $true
    } catch {
        $result.complete = $false
        $result.errors += 'Controlled trace descriptor retention failed: ' + $_.Exception.Message
    }
    try {
        $receiptPath = Join-Path $EvidenceRoot 'controlled-trace-status.json'
        Copy-Item -LiteralPath $statusSource -Destination $receiptPath -ErrorAction Stop
        $receipt = Get-Content -LiteralPath $receiptPath -Raw -ErrorAction Stop |
            ConvertFrom-Json -ErrorAction Stop
        Assert-UacpTraceReceipt -Receipt $receipt -ExpectedPid $ExpectedPid
        $result.status_retained = $true
    } catch {
        $result.complete = $false
        $result.errors += 'Controlled trace finalization failed: ' + $_.Exception.Message
    }
    return $result
}

function Wait-UacpFakeEndpointReady {
    <#.SYNOPSIS Waits for owned fake-endpoint setup and retains a failure receipt. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][object]$Gate,
          [Parameter(Mandatory = $true)][hashtable]$Probe)
    if ($Gate.Wait(5000)) { return }
    if (Test-Path -LiteralPath $Probe.output) {
        $receipt = Get-Content -LiteralPath $Probe.output -Raw -ErrorAction Stop
        throw 'Fake endpoint setup failed before readiness: ' + $receipt
    }
    throw 'Fake endpoint did not become ready within 5000 milliseconds'
}

function Test-UacpExactQueryAce {
    <#.SYNOPSIS Verifies one direct unflagged exact query ACE for the consumer. #>
    [CmdletBinding()]
    param([AllowNull()][object]$Snapshot, [Parameter(Mandatory = $true)][string]$Sid,
          [Parameter(Mandatory = $true)][int]$Mask)
    if ($null -eq $Snapshot) { return $false }
    $acesProperty = $Snapshot.PSObject.Properties['aces']
    if ($null -eq $acesProperty -or $null -eq $acesProperty.Value) { return $false }
    $consumerAces = @($acesProperty.Value | Where-Object { $_.sid -ceq $Sid })
    if ($consumerAces.Count -ne 1) { return $false }
    $ace = $consumerAces[0]
    return [int]$ace.type -eq 0 -and [int]$ace.flags -eq 0 -and [int]$ace.mask -eq $Mask
}

function Test-UacpP06IdentityProof {
    <#.SYNOPSIS Verifies that P06 reached an exact server-identity rejection with no request bytes. #>
    [CmdletBinding()]
    param([AllowNull()][object]$ClientReply, [AllowNull()][object]$FakeResult,
          [Parameter(Mandatory = $true)][string]$IntendedServerSid,
          [Parameter(Mandatory = $true)][string]$ConsumerSid)
    if ($null -eq $ClientReply -or $null -eq $FakeResult) { return $false }
    $fakeData = if ($FakeResult -is [System.Collections.IDictionary]) { $FakeResult['data'] }
                else { Get-UacpObjectProperty -Object $FakeResult -Name 'data' }
    $fakeToken = if ($FakeResult -is [System.Collections.IDictionary]) { $FakeResult['token'] }
                 else { Get-UacpObjectProperty -Object $FakeResult -Name 'token' }
    $security = Get-UacpObjectProperty -Object $fakeData -Name 'security'
    $process = Get-UacpObjectProperty -Object $security -Name 'process'
    $token = Get-UacpObjectProperty -Object $security -Name 'token'
    if ((Get-UacpObjectProperty -Object $fakeData -Name 'passed' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $fakeData -Name 'candidate_bytes_received' -Default -1) -ne 0 -or
    (Get-UacpObjectProperty -Object $security -Name 'phase') -cne 'fake_endpoint_owned_query_setup' -or
        (Get-UacpObjectProperty -Object $security -Name 'status') -cne 'passed' -or
        (Get-UacpObjectProperty -Object $security -Name 'intended_sid') -cne $IntendedServerSid -or
        (Get-UacpObjectProperty -Object $security -Name 'observed_sid') -cne $IntendedServerSid -or
        (Get-UacpObjectProperty -Object $security -Name 'consumer_sid') -cne $ConsumerSid -or
        (Get-UacpObjectProperty -Object $fakeToken -Name 'sid') -cne $IntendedServerSid -or
        (Get-UacpObjectProperty -Object $process -Name 'requested_access') -cne '0x61000' -or
        (Get-UacpObjectProperty -Object $process -Name 'granted_access') -cne '0x1000' -or
        (Get-UacpObjectProperty -Object $token -Name 'requested_access') -cne '0x60008' -or
        (Get-UacpObjectProperty -Object $token -Name 'granted_access') -cne '0x8' -or
        (Get-UacpObjectProperty -Object $process -Name 'handle_acquired' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $token -Name 'handle_acquired' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $process -Name 'update_completed' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $token -Name 'update_completed' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $process -Name 'handle_close_succeeded' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $token -Name 'handle_close_succeeded' -Default $false) -ne $true -or
        (Get-UacpObjectProperty -Object $process -Name 'pid') -ne
            (Get-UacpObjectProperty -Object $fakeToken -Name 'pid')) {
        return $false
    }
    $cleanupErrors = @(Get-UacpObjectProperty -Object $security -Name 'cleanup_errors' -Default @())
    if ($cleanupErrors.Count -ne 0 -or
        -not (Test-UacpExactQueryAce -Snapshot (Get-UacpObjectProperty -Object $process -Name 'dacl_after') `
            -Sid $ConsumerSid -Mask 0x1000) -or
        -not (Test-UacpExactQueryAce -Snapshot (Get-UacpObjectProperty -Object $token -Name 'dacl_after') `
            -Sid $ConsumerSid -Mask 0x8)) {
        return $false
    }
    $requestSentProperty = $ClientReply.PSObject.Properties['request_sent']
    $stage = Get-UacpObjectProperty -Object $ClientReply -Name 'stage'
    $errorKind = Get-UacpObjectProperty -Object $ClientReply -Name 'error'
    $detail = Get-UacpObjectProperty -Object $ClientReply -Name 'detail'
    return $null -ne $requestSentProperty -and
        $stage -ceq 'server_identity' -and
        $errorKind -ceq 'AuthorityError' -and
        $detail -ceq 'Named-pipe server has an unexpected Windows identity' -and
        $requestSentProperty.Value -eq $false -and
        $null -eq (Get-UacpObjectProperty -Object $ClientReply -Name 'response') -and
        $null -eq (Get-UacpObjectProperty -Object $ClientReply -Name 'winerror')
}

function Wait-UacpStartupQueryEvidence {
    <#.SYNOPSIS Waits briefly for PID-bound Authority startup evidence and preserves failures. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][int]$AuthorityPid, [int]$TimeoutSeconds = 30)
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    $source = Join-Path $Script:StateRoot 'authority-query-setup.json'
    $readError = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        $state = [UacpAcceptanceNative]::State('UACPAuthority')
        if ($state.pid -eq 0) {
            throw 'Authority service process exited before startup evidence was available'
        }
        if ($state.pid -ne $AuthorityPid) {
            throw 'Authority PID changed while startup evidence was pending'
        }
        if ($state.state -in @(1, 3)) {
            throw 'Authority service stopped before startup evidence was available'
        }
        if (Test-Path -LiteralPath $source) {
            try {
                $evidence = Get-Content -LiteralPath $source -Raw -ErrorAction Stop |
                    ConvertFrom-Json -ErrorAction Stop
                $evidencePid = Get-UacpObjectProperty -Object $evidence -Name 'authority_pid' -Default 0
                if ([int]$evidencePid -eq $AuthorityPid) {
                    $status = Get-UacpObjectProperty -Object $evidence -Name 'status'
                    if ($status -in @('passed', 'failed')) { return $evidence }
                }
            } catch {
                $readError = $_.Exception.Message
            }
        }
        Start-Sleep -Milliseconds 100
    }
    if ($readError) {
        throw 'Authority startup evidence did not become ready: ' + $readError
    }
    throw 'Authority startup evidence did not become ready within timeout'
}

function Start-UacpService {
    <#.SYNOPSIS Starts an owned SCM service and requires a live process within sixty seconds. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Name)
    if ($PSCmdlet.ShouldProcess($Name, 'Start owned service')) {
        if ($Script:ServiceWitnesses.ContainsKey($Name) -and
            (-not $Script:ServiceWitnesses[$Name].exited -or $null -ne $Script:ServiceWitnesses[$Name].witness)) {
            throw "Previous service process exit or witness closure is unconfirmed: $Name"
        }
        $Script:ServiceWitnesses[$Name] = @{ pid = 0; witness = $null; exited = $false }
        (Get-Service -Name $Name -ErrorAction Stop).Start()
        $deadline = [DateTime]::UtcNow.AddSeconds(60)
        do {
            $state = [UacpAcceptanceNative]::State($Name)
            $record = $Script:ServiceWitnesses[$Name]
            if ($state.pid -ne 0 -and $null -eq $record.witness) {
                $witness = [UacpAcceptanceNative]::WatchProcessExit([int]$state.pid)
                $record.pid = [int]$state.pid
                $record.witness = $witness
                $current = [UacpAcceptanceNative]::State($Name)
                if ($current.pid -ne 0 -and $current.pid -ne $state.pid) {
                    throw "Service process changed while acquiring exit witness for PID $($state.pid)"
                }
                $state = $current
            }
            if ($state.state -eq 4 -and $null -ne $record.witness) { return $state }
            if ($state.state -eq 1) { throw "Service $Name stopped during startup" }
            Start-Sleep -Milliseconds 20
        } while ([DateTime]::UtcNow -lt $deadline)
        throw "Service $Name did not start within deadline"
    }
}

function Stop-UacpService {
    <#.SYNOPSIS Stops an owned service without forceful termination. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Name)
    if ($PSCmdlet.ShouldProcess($Name, 'Stop owned service gracefully')) {
        $deadline = [DateTime]::UtcNow.AddSeconds(30)
        $oldPid = [UacpAcceptanceNative]::State($Name).pid
        $record = if ($Script:ServiceWitnesses.ContainsKey($Name)) { $Script:ServiceWitnesses[$Name] } else { $null }
        $witness = if ($null -ne $record) { $record.witness } else { $null }
        $stopError = $null
        $result = $null
        try {
            if ($null -ne $record -and $record.exited -and $oldPid -ne 0) {
                throw "Service process appeared after the previous witnessed exit: $Name"
            }
            if ($null -ne $record -and $record.pid -ne 0 -and $oldPid -ne 0 -and $record.pid -ne $oldPid) {
                throw "Service process changed since exit witness was acquired for PID $($record.pid)"
            }
            if ($null -eq $witness -and $oldPid -ne 0 -and ($null -eq $record -or -not $record.exited)) {
                $witness = [UacpAcceptanceNative]::WatchProcessExit([int]$oldPid)
                $record = @{ pid = [int]$oldPid; witness = $witness; exited = $false }
                $Script:ServiceWitnesses[$Name] = $record
                if ([UacpAcceptanceNative]::State($Name).pid -ne $oldPid) {
                    throw "Service process changed while acquiring exit witness for PID $oldPid"
                }
            }
            $service = Get-Service -Name $Name -ErrorAction Stop
            if ($service.Status -ne 'Stopped') {
                Stop-Service -Name $Name -NoWait -ErrorAction Stop
            }
            $remaining = $deadline - [DateTime]::UtcNow
            if ($remaining.TotalMilliseconds -le 0) { throw 'Service stop deadline expired' }
            $service.WaitForStatus('Stopped', $remaining)
            if ([UacpAcceptanceNative]::State($Name).state -ne 1) { throw 'SCM stop not confirmed' }
            $exited = $null -ne $record -and $record.exited
            if ($null -ne $witness) {
                $remaining = $deadline - [DateTime]::UtcNow
                $milliseconds = [int][Math]::Max(0, [Math]::Floor($remaining.TotalMilliseconds))
                if ($witness.Wait($milliseconds) -ne 0) {
                    throw "Stopped service process $oldPid did not exit within deadline"
                }
                $exited = $true
                $record.exited = $true
            }
            $witnessedPid = if ($null -ne $record -and $record.pid -ne 0) { $record.pid } else { $oldPid }
            $result = @{ name = $Name; stopped = $true; pid = $witnessedPid; process_exited = $exited }
        } catch {
            $stopError = $_
        } finally {
            if ($null -ne $witness -and $null -ne $record -and $record.exited) {
                try { $witness.Dispose(); $record.witness = $null }
                catch {
                    if ($null -ne $stopError) {
                        throw "Service stop failed: $($stopError.Exception.Message); exit witness closure failed: $($_.Exception.Message)"
                    }
                    throw
                }
            }
        }
        if ($null -ne $stopError) { throw $stopError }
        return $result
    }
}

function Observe-UacpQuerySetup {
    <#.SYNOPSIS Observes the service-owned Authority query setup without changing DACLs. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([AllowNull()][object]$ServiceEvidence = $null)
    $state = [UacpAcceptanceNative]::State('UACPAuthority')
    if ($state.pid -eq 0) { throw 'Authority service process is not running' }
    if ($PSCmdlet.ShouldProcess($state.pid, 'Observe service-owned process/token query setup')) {
        if ($null -eq $ServiceEvidence) {
            $ServiceEvidence = Wait-UacpStartupQueryEvidence -AuthorityPid ([int]$state.pid) -TimeoutSeconds 30
        }
        $authority = [UacpAcceptanceNative]::Observe([int]$state.pid)
        $coordinator = [UacpAcceptanceNative]::Observe(0)
        if ($authority.sid -ne $Script:Identities.authority) { throw 'Authority service process has wrong SID' }
        $nativeDiagnostic = [UacpAcceptanceNative]::QueryRightsObservation([int]$state.pid)
        $nativeDiagnosticPid = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'pid' -Default ([int]$state.pid)
        $evidencePid = Get-UacpObjectProperty -Object $ServiceEvidence -Name 'authority_pid' -Default 0
        if ([int]$evidencePid -ne [int]$state.pid) {
            throw 'Startup evidence PID does not match the current Authority process'
        }
        $nativeDiagnostic.diagnosticError = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'diagnosticError'
        $Script:SetupDiagnostic = [ordered]@{
            phase = 'authority_service_owned_query_setup'
            coordinator_identity = @{
                pid = $coordinator.pid
                sid = $coordinator.sid
                groups = $coordinator.groups
                privilege_states = $coordinator.privilegeStates
            }
            authority_identity = @{
                pid = $authority.pid
                sid = $authority.sid
                groups = $authority.groups
                privilege_states = $authority.privilegeStates
            }
            process_requested_access = '0x61000'
            process_open_succeeded = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processOpenSucceeded' -Default $false)
            process_open_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processOpenWinerror' -Default $null
            process_dacl_before = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processDaclBefore'
            process_dacl_after = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processDaclAfter'
            process_dacl_update_completed = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processDaclUpdateSucceeded' -Default $false)
            process_dacl_update_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processDaclUpdateWinerror' -Default $null
            process_dacl_update_intent = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processDaclUpdateIntent'
            token_requested_access = '0x60008'
            token_open_completed = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenOpenSucceeded' -Default $false)
            token_open_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenOpenWinerror' -Default $null
            token_dacl_before = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenDaclBefore'
            token_dacl_after = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenDaclAfter'
            token_dacl_update_completed = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenDaclUpdateSucceeded' -Default $false)
            token_dacl_update_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenDaclUpdateWinerror' -Default $null
            token_dacl_update_intent = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenDaclUpdateIntent'
            process_handle_acquired = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processHandleAcquired' -Default $false)
            process_handle_close_attempted = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processHandleCloseAttempted' -Default $false)
            process_handle_close_succeeded = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processHandleCloseSucceeded' -Default $false)
            process_handle_close_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'processHandleCloseWinerror' -Default $null
            token_handle_acquired = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenHandleAcquired' -Default $false)
            token_handle_close_attempted = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenHandleCloseAttempted' -Default $false)
            token_handle_close_succeeded = [bool](Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenHandleCloseSucceeded' -Default $false)
            token_handle_close_winerror = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'tokenHandleCloseWinerror' -Default $null
            original_error = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'originalError'
            diagnostic_error = Get-UacpObjectProperty -Object $nativeDiagnostic -Name 'diagnosticError'
            service_setup_evidence = $ServiceEvidence
        }
        try {
            Write-UacpJson -Path (Join-Path $EvidenceRoot 'query-permissions.json') -Value $Script:SetupDiagnostic
        } catch {
            $Script:SetupDiagnostic.diagnostic_evidence_error = $_.Exception.Message
            $Script:Journal.errors += 'Setup diagnostic evidence retention failed: ' + $_.Exception.Message
        }
        $serviceStatus = Get-UacpObjectProperty -Object $ServiceEvidence -Name 'status'
        $servicePassed = $null -ne $ServiceEvidence -and $serviceStatus -eq 'passed'
        $success = $Script:SetupDiagnostic.process_open_succeeded -and
            $Script:SetupDiagnostic.process_handle_close_succeeded -and $servicePassed
        if (-not $success) {
            $nativeError = if ($Script:SetupDiagnostic.process_open_winerror) { $Script:SetupDiagnostic.process_open_winerror }
                           elseif ($null -ne (Get-UacpObjectProperty -Object $ServiceEvidence -Name 'winerror')) {
                               Get-UacpObjectProperty -Object $ServiceEvidence -Name 'winerror'
                           }
                           else { $null }
            $serviceError = Get-UacpObjectProperty -Object $ServiceEvidence -Name 'error'
            $message = if ($serviceError) { $serviceError }
                       elseif ($Script:SetupDiagnostic.original_error) { $Script:SetupDiagnostic.original_error }
                       else { 'Authority service-owned process/token query setup failed' }
            if ($null -ne $nativeError) { $message += '; winerror=' + $nativeError }
            throw $message
        }
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'query-descriptors.json') -Value @{
            pid = $state.pid
            descriptors = @($Script:SetupDiagnostic.process_dacl_after, $Script:SetupDiagnostic.token_dacl_after)
        }
    }
}

function Get-UacpAdministrativeProbe {
    <#.SYNOPSIS Captures read-only administrator source/preflight/audit evidence. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Action, [hashtable]$Details = @{})
    $plan = Join-Path $Script:PlanRoot ('admin-' + $Action + '.json')
    $output = Join-Path $EvidenceRoot ('admin-' + $Action + '-' + [Guid]::NewGuid().ToString('N') + '.json')
    if ($Details.ContainsKey('action')) { throw 'Administrative probe details cannot replace its action' }
    $inputData = @{ action = $Action } + $Details
    Write-UacpJson -Path $plan -Value $inputData
    Invoke-UacpPython -Interpreter $Script:Python -Arguments @('-I', '-B', (Join-Path $Script:HelperRoot 'native_probe.py'), '--plan', $plan, '--output', $output) | Out-Null
    return (Get-Content -LiteralPath $output -Raw -ErrorAction Stop | ConvertFrom-Json).result
}

function New-UacpGate {
    <#.SYNOPSIS Creates a unique non-inheritable event with distinct wait/signal permissions. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$ExtraAces)
    if ($PSCmdlet.ShouldProcess($Name, 'Create bounded test gate')) {
        $Script:Journal.events += @{ name = $Name }; Save-UacpJournal
        $gate = [UacpAcceptanceNative]::Event($Name, ('O:BAG:BAD:P(A;;GA;;;BA)(A;;GA;;;SY)' + $ExtraAces))
        $Script:Events.Add($gate)
        return $gate
    }
}

function Invoke-UacpControlledCase {
    <#.SYNOPSIS Exercises a real disconnect/deadline and rejects harness interference or replay. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Id, [Parameter(Mandatory = $true)][string]$Mode,
          [Parameter(Mandatory = $true)][string]$CandidateId, [Parameter(Mandatory = $true)][string]$HealthCandidate)
    $Script:ActiveAssertion = $Id
    $role = if ($Mode -eq 'deadline-read') { 'consumer' } else { 'reviewer' }
    $channel = if ($role -eq 'consumer') { 'submission' } else { 'reviewer' }
    $prefix = 'Global\UACP.Acceptance.' + $Script:Nonce + '.' + $Id
    $arrivalName = $prefix + '.arrival'; $releaseName = $prefix + '.release'; $closedName = $prefix + '.closed'
    $arrival = New-UacpGate -Name $arrivalName -ExtraAces ('(A;;0x2;;;' + $Script:Identities.authority + ')(A;;0x100000;;;' + $Script:Identities[$role] + ')')
    $release = New-UacpGate -Name $releaseName -ExtraAces ('(A;;0x100000;;;' + $Script:Identities.authority + ')')
    $closed = New-UacpGate -Name $closedName -ExtraAces ('(A;;0x2;;;' + $Script:Identities[$role] + ')')
    $before = Get-UacpAdministrativeProbe -Action audit
    $request = @{ operation = 'review_report'; candidate_id = $CandidateId }
    Write-UacpJson -Path $Script:AuthorityControl -Value @{ case_id = $Id; mode = $Mode; candidate_id = $CandidateId; arrival = $arrivalName; release = $releaseName }
    $probe = Start-UacpProbe -Role $role -Plan @{ action = 'peer'; mode = $Mode; channel = $channel; request = $request; arrival = $arrivalName; closed = $closedName }
    if ($Mode -notlike 'deadline-*') {
        if (-not $arrival.Wait(5000) -or -not $closed.Wait(1500)) { $release.Signal(); throw 'Controlled peer/gate coordination failed' }
        $release.Signal()
    }
    $result = Receive-UacpProbe -Probe $probe
    $closeDeadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $caseTrace = @(Get-Content -LiteralPath $Script:TracePath -ErrorAction Stop | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.case_id -eq $Id })
        $closedObserved = @($caseTrace | Where-Object { $_.event -eq 'connection_closed' }).Count -eq 1
        if (-not $closedObserved) { Start-Sleep -Milliseconds 50 }
    } while (-not $closedObserved -and [DateTime]::UtcNow -lt $closeDeadline)
    if (-not $closedObserved) { throw 'Target connection cleanup was not observed' }
    $after = Get-UacpAdministrativeProbe -Action audit
    Write-UacpJson -Path $Script:AuthorityControl -Value @{ case_id = 'idle' }
    $health = Invoke-UacpProbe -Role consumer -Plan @{ action = 'request'; channel = 'submission'; request = @{ operation = 'status'; candidate_id = $HealthCandidate }; expect = 'accepted' }
    $reviewerHealth = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'request'; channel = 'reviewer'; request = @{ operation = 'review_report'; candidate_id = $HealthCandidate }; expect = 'accepted' }
    $validatorHealth = Invoke-UacpProbe -Role validator -Plan @{ action = 'request'; channel = 'validator'; request = @{ operation = 'claim' }; expect = 'accepted' }
    $trace = @(Get-Content -LiteralPath $Script:TracePath -ErrorAction Stop | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.case_id -eq $Id })
    if (@($trace | Where-Object { $_.event -eq 'harness_blocked' }).Count -gt 0) { throw 'Controlled scheduling interference: assertion blocked' }
    $disconnects = @($trace | Where-Object { $_.event -eq 'python_exception' -and $_.winerror -in @(109, 232, 233) })
    if ($Mode -like 'deadline-*') {
        $calls = @($trace | Where-Object { $_.event -eq 'c_call' })
        $cancel = @($calls | Where-Object { $_.api -eq 'CancelIo' })
        $completion = @($trace | Where-Object { $_.api -eq 'GetOverlappedResult' -and $_.event -in @('c_return', 'c_exception') })
        $closes = @($calls | Where-Object { $_.api -eq 'Close' })
        $passed = @($trace | Where-Object { $_.event -eq 'deadline_wait' }).Count -gt 0 -and
            $cancel.Count -gt 0 -and $completion.Count -gt 0 -and $closes.Count -gt 0 -and
            $completion[-1].time -ge $cancel[0].time -and $closes[-1].time -ge $completion[-1].time
    } else {
        $passed = $disconnects.Count -gt 0 -and @($trace | Where-Object { $_.event -eq 'gate_exit' -and $_.wait -eq 0 }).Count -eq 1
        if ($Mode -eq 'partial') { $passed = $passed -and $result.data.received_bytes -eq 65536 }
    }
    $increment = if ($Mode -eq 'deadline-read') { 0 } else { 1 }
    $passed = $passed -and ($after.audit.counts.challenges - $before.audit.counts.challenges -eq $increment) -and
        @($trace | Where-Object { $_.event -eq 'connection_closed' -and $_.code_references_unchanged }).Count -eq 1
    Add-UacpObservation -Id $Id -Passed $passed -Proof @{ token = $result.token; ipc = @($result.data, $health.data, $reviewerHealth.data, $validatorHealth.data); trace = $trace; audit = @{ before = $before; after = $after }; source = $Script:SourceBefore }
    Write-UacpJson -Path $Script:AuthorityControl -Value @{ case_id = 'idle' }
}

function Get-UacpFourCaseProblems {
    <#.SYNOPSIS Checks evidence completeness without predicting open outcomes. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Report,
          [Parameter(Mandatory = $true)][hashtable]$Cleanup)
    $problems = @()
    if ($Report.errors.Count -gt 0 -or $Cleanup.errors.Count -gt 0 -or $Script:ForcedTermination) {
        $problems += 'Diagnostic or cleanup errors'
    }
    if ($null -eq $Report.server_final -or $null -eq $Report.server_ready) {
        return @($problems + 'Missing service evidence')
    }
    $server = $Report.server_final
    if (-not $Cleanup.ContainsKey('diagnostic_service_exit') -or
        $null -eq $Cleanup.diagnostic_service_exit -or
        $Cleanup.diagnostic_service_exit.status -ne 'exited' -or
        $Cleanup.diagnostic_service_exit.pid -ne $Report.service_state.pid -or
        $Cleanup.diagnostic_service_exit.handle_close -ne 'closed') {
        $problems += 'Diagnostic service process exit is not independently confirmed'
    }
    if ($server.phase -ne 'closed' -or @($server.errors).Count -gt 0 -or
        $server.token.sid -ne $Report.identities.authority -or
        $server.token.pid -ne $Report.service_state.pid -or $Report.service_state.state -ne 4) {
        $problems += 'Service identity, state, or finalization invalid'
    }
    if ($Report.identities.consumer -eq $Report.identities.unconfigured -or
        @($server.cases).Count -ne 4 -or @($Report.clients).Count -ne 2) {
        $problems += 'Case count or client identities invalid'
    }
    foreach ($spec in $Report.cases) {
        $matches = @($server.cases | Where-Object { $_.case -eq $spec.case })
        if ($matches.Count -ne 1) { $problems += "$($spec.case): missing server"; continue }
        $item = $matches[0]
        $serverArgs = $item.create_named_pipe_arguments
        if ($item.create.status -ne 'created' -or $item.connect.status -ne 'pending_or_connected' -or
            $item.security_object_type -ne 6 -or $item.dacl.status -ne 'observed' -or
            $item.label.status -notin @('observed', 'unavailable') -or
            $serverArgs.name -ne $spec.pipe_name -or $serverArgs.open_mode -ne 0x40080003 -or
            $serverArgs.pipe_mode -ne 8 -or $serverArgs.max_instances -ne 1 -or
            $serverArgs.in_buffer_size -ne 65536 -or $serverArgs.out_buffer_size -ne 65536 -or
            $serverArgs.default_timeout -ne 5000 -or $serverArgs.inherit_handle -ne $false -or
            @($item.close | Where-Object { $_.status -eq 'closed' }).Count -ne 2 -or
            @($item.close | Where-Object { $_.status -ne 'closed' }).Count -gt 0) {
            $problems += "$($spec.case): incomplete server evidence"
        }
        if ($item.dacl.status -eq 'observed') {
            $aces = @($item.dacl.aces)
            $service = @($aces | Where-Object { $_.type -eq 0 -and $_.sid -eq $Report.identities.authority -and $_.mask -eq 0x1F01FF })
            $consumer = @($aces | Where-Object { $_.type -eq 0 -and $_.sid -eq $Report.identities.consumer -and $_.mask -eq $spec.allow_mask })
            if ($aces.Count -ne 2 -or $service.Count -ne 1 -or $consumer.Count -ne 1) {
                $problems += "$($spec.case): observed DACL differs from intended ACEs"
            }
        }
        $clients = @($Report.clients | Where-Object { $_.role -eq $spec.role })
        if ($clients.Count -ne 1) { $problems += "$($spec.case): missing client"; continue }
        $client = $clients[0]
        $attempts = @($client.diagnostic.attempts | Where-Object { $_.case -eq $spec.case })
        if (-not $client.diagnostic.identity_matches -or $client.token.sid -ne $Report.identities[$spec.role] -or
            $attempts.Count -ne 1) { $problems += "$($spec.case): client identity or attempt invalid"; continue }
        $attempt = $attempts[0]
        $clientArgs = $attempt.createfile_arguments
        if ($attempt.readiness.status -ne 'ready' -or $attempt.open.status -notin @('opened', 'failed') -or
            ($attempt.open.status -eq 'opened' -and $attempt.close.status -ne 'closed') -or
            $clientArgs.name -ne $spec.pipe_name -or $clientArgs.desired_access -ne $spec.request_mask -or
            $clientArgs.share_mode -ne 0 -or $null -ne $clientArgs.security_attributes -or
            $clientArgs.creation_disposition -ne 3 -or $clientArgs.flags -ne 0x40000000 -or
            $null -ne $clientArgs.template_handle -or $attempt.bytes_sent -ne 0) {
            $problems += "$($spec.case): incomplete client evidence"
        }
    }
    return $problems
}

function Complete-UacpFourCaseExitWitness {
    <#.SYNOPSIS Records bounded exit confirmation and closure of the retained process handle. #>
    [CmdletBinding()]
    param([AllowNull()][object]$Witness, [int]$ExpectedPid)
    $result = @{
        pid = $ExpectedPid; access = 0x100000; acquired = ($null -ne $Witness)
        status = 'not_confirmed'; wait_milliseconds = 30000; wait_result = $null
        handle_close = 'not_acquired'; errors = @()
    }
    if ($null -eq $Witness) { return $result }
    try {
        if ($Witness.pid -ne $ExpectedPid -or $ExpectedPid -le 0) { throw 'Exit witness PID mismatch' }
        $result.wait_result = $Witness.Wait(30000)
        if ($result.wait_result -eq 0) { $result.status = 'exited' }
        else { $result.errors += 'Process exit wait returned ' + $result.wait_result }
    } catch {
        $result.errors += $_.Exception.ToString()
    } finally {
        try { $Witness.Dispose(); $result.handle_close = 'closed' }
        catch { $result.handle_close = 'failed'; $result.errors += $_.Exception.ToString() }
    }
    return $result
}

function Wait-UacpFourCaseReport {
    <#.SYNOPSIS Waits for the diagnostic service's bounded ready or closed report. #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$Path,
          [Parameter(Mandatory = $true)][string]$Phase)
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath $Path -PathType Leaf) {
            $report = Get-Content -LiteralPath $Path -Raw -ErrorAction Stop | ConvertFrom-Json
            if ($report.phase -eq $Phase) { return $report }
            if ($Phase -eq 'ready' -and $report.phase -eq 'closed') {
                throw ('Diagnostic service closed before readiness: ' + ($report | ConvertTo-Json -Depth 20 -Compress))
            }
        }
        Start-Sleep -Milliseconds 100
    }
    throw "Diagnostic service did not reach phase $Phase within 30 seconds"
}

function Invoke-UacpFourCaseReproduction {
    <#.SYNOPSIS Runs only the four no-payload diagnostic cases under existing identities. #>
    [CmdletBinding()]
    param()
    $specs = @(
        @{ case = 'A'; role = 'consumer'; allow_mask = 0x100003; request_mask = 0x100003 },
        @{ case = 'B'; role = 'consumer'; allow_mask = 0x100083; request_mask = 0x100003 },
        @{ case = 'C'; role = 'consumer'; allow_mask = 0x100083; request_mask = 0x100083 },
        @{ case = 'D'; role = 'unconfigured'; allow_mask = 0x100083; request_mask = 0x100003 }
    )
    foreach ($spec in $specs) {
        $spec.pipe_name = '\\.\pipe\UACP.FourCase.' + $Script:Nonce + '.' + $spec.case + '.' + [Guid]::NewGuid().ToString('N')
    }
    $control = Join-Path $Script:PlanRoot 'four-case-control.json'
    $output = Join-Path (Join-Path $Script:ScratchRoot 'authority') 'four-case-server.json'
    $Script:FourCaseReport = @{
        kind = 'four-case-reproduction'; acceptance_verdict = 'not evaluated'
        status = 'incomplete'; hypotheses = 'Outcomes are observations, not predetermined verdicts.'
        identities = $Script:Identities; cases = $specs; server_ready = $null
        server_final = $null; clients = @(); errors = @()
    }
    $failure = $null
    try {
        Write-UacpJson -Path $control -Value @{
            action = 'run'; service_sid = $Script:Identities.authority
            consumer_sid = $Script:Identities.consumer; cases = $specs
        }
        $command = '"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') +
            '" pipe_reproduction --control "' + $control + '" --output "' + $output + '"'
        [UacpAcceptanceNative]::Configure('UACPAuthority', $command)
        $state = Start-UacpService -Name UACPAuthority
        $Script:FourCaseReport.service_state = $state
        $Script:FourCaseExitWitness = [UacpAcceptanceNative]::WatchProcessExit([int]$state.pid)
        $witnessState = [UacpAcceptanceNative]::State('UACPAuthority')
        if ($witnessState.pid -ne $state.pid -or $witnessState.state -ne 4) {
            throw 'Service PID or state changed while acquiring the exit witness'
        }
        $ready = Wait-UacpFourCaseReport -Path $output -Phase 'ready'
        $Script:FourCaseReport.server_ready = $ready
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'four-case-report.json') -Value $Script:FourCaseReport
        if ($ready.token.sid -ne $Script:Identities.authority -or $ready.token.pid -ne $state.pid) {
            throw 'Diagnostic service identity or PID mismatch'
        }
        foreach ($role in @('consumer', 'unconfigured')) {
            $selected = @($specs | Where-Object { $_.role -eq $role })
            $result = Invoke-UacpProbe -Role $role -Plan @{
                action = 'four_case_reproduction'; cases = $selected
                expected_sid = $Script:Identities[$role]
                progress_path = Join-Path (Join-Path $Script:ScratchRoot $role) 'four-case-progress.json'
            }
            $Script:FourCaseReport.clients += @{ role = $role; token = $result.token; diagnostic = $result.data.diagnostic }
            Write-UacpJson -Path (Join-Path $EvidenceRoot 'four-case-report.json') -Value $Script:FourCaseReport
        }
    } catch {
        $failure = $_
        $Script:FourCaseReport.errors += $_.Exception.ToString()
    } finally {
        try {
            Write-UacpJson -Path $control -Value @{ action = 'release' }
            $Script:FourCaseReport.server_final = Wait-UacpFourCaseReport -Path $output -Phase 'closed'
        } catch {
            $Script:FourCaseReport.errors += ('Server release or final evidence failed: ' + $_.Exception.ToString())
        }
        try { Write-UacpJson -Path (Join-Path $EvidenceRoot 'four-case-report.json') -Value $Script:FourCaseReport }
        catch {
            $Script:FourCaseReport.errors += ('Diagnostic evidence retention failed: ' + $_.Exception.ToString())
            if ($null -eq $failure) { $failure = $_ }
        }
    }
    if ($null -ne $failure) { throw $failure }
    if ($Script:FourCaseReport.errors.Count -gt 0) { throw 'Diagnostic release or evidence retention failed' }
}

try {
    Test-UacpExecutionAdmission -ReviewedSha $ReviewedSha -EvidenceRoot $EvidenceRoot
    Initialize-UacpEvidenceRoot -Path $EvidenceRoot
    $runtimeMetadata = Join-Path $env:RUNNER_TEMP 'uacp-runtime-metadata.json'
    if (Test-Path -LiteralPath $runtimeMetadata -PathType Leaf) {
        $metadata = Get-Content -LiteralPath $runtimeMetadata -Raw -ErrorAction Stop | ConvertFrom-Json
        Write-UacpJson -Path (Join-Path $EvidenceRoot 'runner-metadata.json') -Value $metadata
    }
    $catalog = Invoke-UacpPython -Interpreter (Get-Command python -ErrorAction Stop).Source -Arguments @(
        (Join-Path $Script:RepositoryRoot 'tests\windows_acceptance\acceptance_assertions.py'), 'catalog') | ConvertFrom-Json
    foreach ($spec in $catalog) {
        $Script:Rows[$spec.id] = @{ id = $spec.id; role = $spec.role; host = $spec.host; expected_result = $spec.expected_result;
                                  expected_sid = ''; observed_sid = ''; outcome = 'not executed'; evidence = @() }
    }
    if ($FixtureResult -ne 'success' -or $WhatIfPreference -or -not $AuthorizeRunnerProvisioning) {
        throw 'Acceptance blocked: passing fixtures and disposable-runner provisioning authorization required'
    }
    $head = & git -C $Script:RepositoryRoot rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -cne $ReviewedSha) { throw 'Checkout differs from reviewed SHA' }
    $Script:SourceContract.checked_out_sha = [string]$head
    $workingDiff = @(& git -C $Script:RepositoryRoot diff --name-status $Script:ApprovedSourceRevision -- src)
    $workingExit = $LASTEXITCODE
    $committedDiff = @(& git -C $Script:RepositoryRoot diff --name-status $Script:ApprovedSourceRevision $head -- src)
    $committedExit = $LASTEXITCODE
    $untrackedSource = @(& git -C $Script:RepositoryRoot ls-files --others --exclude-standard -- src)
    $untrackedExit = $LASTEXITCODE
    $Script:SourceContract.working_tree_source_diff = @($workingDiff)
    $Script:SourceContract.committed_source_diff = @($committedDiff)
    $Script:SourceContract.untracked_source_files = @($untrackedSource)
    $Script:SourceContract.working_tree_matches_approved_revision = ($workingExit -eq 0 -and $workingDiff.Count -eq 0 -and $untrackedExit -eq 0 -and $untrackedSource.Count -eq 0)
    $Script:SourceContract.committed_checkout_matches_approved_revision = ($committedExit -eq 0 -and $committedDiff.Count -eq 0)
    $Script:SourceContract.source_guard = if (
        $Script:SourceContract.working_tree_matches_approved_revision -and
        $Script:SourceContract.committed_checkout_matches_approved_revision
    ) { 'pass' } else { 'fail' }
    if ($Script:SourceContract.source_guard -ne 'pass') {
        throw 'Production source differs from the independently pinned approved source revision'
    }
    if ($FourCaseReproduction -and $InitialSubmissionDiagnostic) {
        throw 'Initial submission diagnostics cannot be combined with four-case reproduction'
    }
    if (-not $PSCmdlet.ShouldProcess('Disposable GitHub runner', 'Provision and test reviewed UACP boundaries')) { throw 'Provisioning was not authorized' }
    Add-Type -TypeDefinition $Script:NativeCode -ErrorAction Stop
    $coordinator = [UacpAcceptanceNative]::Observe(0)
    if ($coordinator.groups -notcontains 'S-1-5-32-544') { throw 'Administrative coordinator token required' }
    $Script:Identities.coordinator = $coordinator.sid
    foreach ($name in @('UACPAuthority', 'UACPValidator')) {
        if (Get-Service -Name $name -ErrorAction SilentlyContinue) { throw 'Refusing pre-existing service' }
    }
    $Script:BuildRoot = Join-Path $env:RUNNER_TEMP ('uacp-build-' + $Script:Nonce)
    $Script:ScratchRoot = Join-Path $env:RUNNER_TEMP ('uacp-actors-' + $Script:Nonce)
    foreach ($path in @($Script:InstallRoot, $Script:StateRoot, $Script:BuildRoot, $Script:ScratchRoot)) { New-UacpOwnedDirectory -Path $path }
    $archive = Join-Path $Script:BuildRoot 'python.nupkg'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile $archive -ErrorAction Stop
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne
        '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8') { throw 'Pinned Python archive hash mismatch' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($archive, (Join-Path $Script:BuildRoot 'runtime'))
    Copy-Item -LiteralPath (Join-Path $Script:BuildRoot 'runtime\tools') -Destination (Join-Path $Script:InstallRoot 'Python') -Recurse -ErrorAction Stop
    $Script:Python = Join-Path $Script:InstallRoot 'Python\python.exe'
    $wheelhouse = Join-Path $Script:BuildRoot 'wheels'
    New-Item -ItemType Directory -Path $wheelhouse -ErrorAction Stop | Out-Null
    $buildPython = (Get-Command python -ErrorAction Stop).Source
    $lock = Join-Path $PSScriptRoot 'requirements.lock'
    Invoke-UacpPython -Interpreter $buildPython -Arguments @('-m', 'pip', 'download', '--require-hashes', '--only-binary=:all:', '--dest', $wheelhouse, '-r', $lock) | Out-Null
    Invoke-UacpPython -Interpreter $buildPython -Arguments @('-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:', '--no-index', '--find-links', $wheelhouse, '-r', $lock) | Out-Null
    Push-Location $Script:RepositoryRoot
    try { Invoke-UacpPython -Interpreter $buildPython -Arguments @('-m', 'pip', 'wheel', '--no-deps', '--no-build-isolation', '--wheel-dir', $wheelhouse, '.') | Out-Null }
    finally { Pop-Location }
    $pipWheel = (Get-ChildItem -LiteralPath $wheelhouse -Filter 'pip-*.whl' -ErrorAction Stop).FullName
    $bootstrap = Join-Path $Script:InstallRoot 'pip.whl'
    Copy-Item -LiteralPath $pipWheel -Destination $bootstrap -ErrorAction Stop
    $bootstrapCode = 'import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module("pip",run_name="__main__")'
    Invoke-UacpPython -Interpreter $Script:Python -Arguments @('-I', '-B', '-c', $bootstrapCode, $bootstrap, 'install', '--no-compile', '--require-hashes', '--only-binary=:all:', '--no-index', '--find-links', $wheelhouse, '-r', $lock) | Out-Null
    $projectWheel = (Get-ChildItem -LiteralPath $wheelhouse -Filter 'universal_agent_control_plane-*.whl' -ErrorAction Stop).FullName
    $projectHash = (Get-FileHash -LiteralPath $projectWheel -Algorithm SHA256).Hash.ToLowerInvariant()
    $manifest = Join-Path $Script:BuildRoot 'project.lock'
    [System.IO.File]::WriteAllText($manifest, ('universal-agent-control-plane==0.1.0 --hash=sha256:' + $projectHash))
    Invoke-UacpPython -Interpreter $Script:Python -Arguments @('-I', '-B', '-m', 'pip', 'install', '--no-compile', '--no-deps', '--require-hashes', '--no-index', '--find-links', $wheelhouse, '-r', $manifest) | Out-Null
    Invoke-UacpPython -Interpreter $Script:Python -Arguments @('-I', '-B', '-m', 'pip', 'check') | Out-Null
    $Script:HelperRoot = Join-Path $Script:InstallRoot 'acceptance'
    New-Item -ItemType Directory -Path $Script:HelperRoot -ErrorAction Stop | Out-Null
    foreach ($helper in @('native_probe.py', 'native_service_host.py', 'acceptance_assertions.py', 'pipe_reproduction.py')) {
        Copy-Item -LiteralPath (Join-Path $Script:RepositoryRoot ('tests\windows_acceptance\' + $helper)) -Destination $Script:HelperRoot -ErrorAction Stop
    }
    $Script:PlanRoot = Join-Path $Script:InstallRoot 'plans'
    New-Item -ItemType Directory -Path $Script:PlanRoot -ErrorAction Stop | Out-Null
    $Script:AuthorityControl = Join-Path $Script:PlanRoot 'authority-control.json'
    $validatorControl = Join-Path $Script:PlanRoot 'validator-control.json'
    $Script:ValidatorControl = $validatorControl
    $Script:ValidatorOutput = Join-Path $Script:ScratchRoot 'validator\controlled.json'
    Write-UacpJson -Path $Script:AuthorityControl -Value @{ case_id = 'idle' }
    Write-UacpJson -Path $validatorControl -Value @{ case_id = 'idle' }
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured')) { New-UacpCredential -Role $role }
    foreach ($role in @('authority', 'validator')) {
        $name = if ($role -eq 'authority') { 'UACPAuthority' } else { 'UACPValidator' }
        $entry = @{ name = $name; created = $false }; $Script:Journal.services += $entry; Save-UacpJournal
        $command = '"' + $Script:Python + '" -I -B -m universal_agent_control_plane.authority_windows service-host ' + $role
        if ($role -eq 'authority' -and $InitialSubmissionDiagnostic) { $command += ' --diagnose-initial-submission' }
        [UacpAcceptanceNative]::Register($name, $command)
        $entry.created = $true; Save-UacpJournal
        $account = New-Object System.Security.Principal.NTAccount('NT SERVICE', $name)
        $Script:Identities[$role] = $account.Translate([System.Security.Principal.SecurityIdentifier]).Value
    }
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured', 'validator', 'authority')) {
        $scratch = Join-Path $Script:ScratchRoot $role
        New-Item -ItemType Directory -Path $scratch -ErrorAction Stop | Out-Null
        Set-UacpProtection -Path $scratch -Sddl ('O:BAG:BAD:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1301bf;;;' + $Script:Identities[$role] + ')')
    }
    $readers = ''
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured', 'validator', 'authority')) { $readers += '(A;OICI;0x1200a9;;;' + $Script:Identities[$role] + ')' }
    Set-UacpProtection -Path $Script:InstallRoot -Sddl ('O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)' + $readers)
    foreach ($item in Get-ChildItem -LiteralPath $Script:InstallRoot -Recurse -Force -ErrorAction Stop) {
        Set-UacpProtection -Path $item.FullName -Sddl ('O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)' + $readers)
    }
    $stateAcl = 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;0x1201bf;;;' + $Script:Identities.authority + ')(A;OICIIO;0x1301bf;;;' + $Script:Identities.authority + ')'
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured', 'validator')) { $stateAcl += '(A;;0x1200a0;;;' + $Script:Identities[$role] + ')' }
    $digest = Invoke-UacpPython -Interpreter $Script:Python -Arguments @('-I', '-B', '-m', 'universal_agent_control_plane.authority_windows', 'toolchain-digest')
    $config = @{ protocol_version = 1; install_root = $Script:InstallRoot; state_root = $Script:StateRoot; authority_sid = $Script:Identities.authority;
                 validator_sid = $Script:Identities.validator; submitter_sids = @($Script:Identities.consumer, $Script:Identities.other);
                 reviewer_sids = @($Script:Identities.reviewer, $Script:Identities.reviewer_other); validator_toolchain_digest = [string]$digest;
                 policy = @{ version = 'acceptance-static-only'; required_checks = @('inventory', 'python-syntax', 'skillspector', 'behavior', 'runtime') } }
    $configPath = Join-Path $Script:StateRoot 'authority.json'
    Write-UacpJson -Path $configPath -Value $config
    Set-UacpProtection -Path $configPath -Sddl ('O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)' + $readers.Replace('OICI', ''))
    Set-UacpProtection -Path $Script:StateRoot -Sddl $stateAcl
    New-Item -ItemType Directory -Path (Join-Path $Script:StateRoot 'inventories') -ErrorAction Stop | Out-Null
    Set-UacpProtection -Path (Join-Path $Script:StateRoot 'inventories') -Sddl ('O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;' + $Script:Identities.authority + ')')
    if (-not $FourCaseReproduction) {
    $installation = Get-UacpAdministrativeProbe -Action snapshot
    $Script:SourceBefore = $installation.source
    $expectedSourceCode = 'import hashlib,json,pathlib,sys; root=pathlib.Path(sys.argv[1]); print(json.dumps({str(p.relative_to(root)).replace("\\","/"):hashlib.sha256(p.read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in sorted(root.rglob("*.py"))}))'
    $expectedSource = Invoke-UacpPython -Interpreter $buildPython -Arguments @('-I', '-B', '-c', $expectedSourceCode, (Join-Path $Script:RepositoryRoot 'src\universal_agent_control_plane')) | ConvertFrom-Json
    $approvedSourceCode = 'import hashlib,json,subprocess,sys; repo=sys.argv[1]; revision=sys.argv[2]; prefix="src/universal_agent_control_plane/"; files=subprocess.check_output(["git","-C",repo,"ls-tree","-r","--name-only",revision,"--",prefix],text=True).splitlines(); out={p[len(prefix):].replace("\\","/"):hashlib.sha256(subprocess.check_output(["git","-C",repo,"show",revision+":"+p]).replace(b"\r\n",b"\n")).hexdigest() for p in files if p.startswith(prefix) and p.endswith(".py")}; print(json.dumps(out))'
    $approvedSource = Invoke-UacpPython -Interpreter $buildPython -Arguments @('-I', '-B', '-c', $approvedSourceCode, $Script:RepositoryRoot, $Script:ApprovedSourceRevision) | ConvertFrom-Json
    $checkoutSourceMatches = ($expectedSource | ConvertTo-Json -Compress -Depth 5) -ceq ($installation.source.files | ConvertTo-Json -Compress -Depth 5)
    $approvedSourceMatches = ($approvedSource | ConvertTo-Json -Compress -Depth 5) -ceq ($installation.source.files | ConvertTo-Json -Compress -Depth 5)
    $sourceMatches = [bool]$checkoutSourceMatches -and [bool]$approvedSourceMatches -and
        $Script:SourceContract.working_tree_matches_approved_revision -and
        $Script:SourceContract.committed_checkout_matches_approved_revision
    $Script:SourceContract.installed_source_matches_approved_revision = [bool]$approvedSourceMatches
    $Script:SourceContract.installed_source_matches_checked_out_source = [bool]$checkoutSourceMatches
    $descriptors = @()
    foreach ($path in @('C:\', 'C:\Program Files', 'C:\ProgramData', $Script:InstallRoot, $Script:StateRoot, $configPath)) {
        $acl = Get-Acl -LiteralPath $path -ErrorAction Stop
        $descriptors += @{ path = $path; owner_sid = $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value; sddl = $acl.Sddl }
    }
    Add-UacpObservation -Id P01-install -Passed ([bool]$installation.preflight.ready -and $sourceMatches -and $installation.source.version.StartsWith('3.12.10')) -Proof @{ source = $installation.source; deployment = @{ preflight = $installation.preflight; owners_dacls = $descriptors; expected_source = $expectedSource; approved_source = $approvedSource; wheel_sha256 = $projectHash; configuration = $config; image = $env:ImageVersion; coordinator_token = $coordinator }; source_contract = $Script:SourceContract }
    }
    foreach ($credential in $Script:Credentials.Values) { Enable-LocalUser -Name $credential.UserName -ErrorAction Stop }
    if ($FourCaseReproduction) {
        Invoke-UacpFourCaseReproduction
    } else {
    $Script:SetupDiagnostic.phase = 'authority_service_owned_query_setup'
    $Script:ActiveAssertion = 'native_query_setup'
    $serviceEvidencePath = Join-Path $Script:StateRoot 'authority-query-setup.json'
    if (Test-Path -LiteralPath $serviceEvidencePath) {
        Remove-Item -LiteralPath $serviceEvidencePath -Force -ErrorAction Stop
    }
    $authority = Start-UacpService -Name UACPAuthority
    $serviceEvidence = Wait-UacpStartupQueryEvidence -AuthorityPid ([int]$authority.pid) -TimeoutSeconds 30
    Observe-UacpQuerySetup -ServiceEvidence $serviceEvidence
    $validator = Start-UacpService -Name UACPValidator
    foreach ($pair in @(@('authority', $authority.pid), @('validator', $validator.pid))) {
        $token = [UacpAcceptanceNative]::Observe([int]$pair[1])
        Add-UacpObservation -Id ('P02-' + $pair[0]) -Passed ($token.sid -eq $Script:Identities[$pair[0]] -and $token.groups -notcontains 'S-1-5-32-544') -Proof @{ token = $token }
    }
    $Script:ActiveAssertion = 'P05-consumer'
    Invoke-UacpClientAccessDiagnostic | Out-Null
    $submitted = Invoke-UacpProbe -Role consumer -Plan @{ action = 'submission' }
    if ($InitialSubmissionDiagnostic) {
        [UacpAcceptanceNative]::Configure('UACPAuthority', ('"' + $Script:Python +
            '" -I -B -m universal_agent_control_plane.authority_windows service-host authority'))
    }
    $candidateId = $submitted.data.candidate_id
    Add-UacpObservation -Id P05-consumer -Passed $true -Proof @{ token = $submitted.token; ipc = $submitted.data }
    $productionValidatorToken = [UacpAcceptanceNative]::Observe([int]$validator.pid)
    $Script:ProductionValidatorToken = $productionValidatorToken
    $validatorBound = $submitted.data.status.report.validation.validator_sid -eq $productionValidatorToken.sid
    Add-UacpObservation -Id P07-validator -Passed $validatorBound -Proof @{ token = $productionValidatorToken; ipc = $submitted.data; audit = (Get-UacpAdministrativeProbe -Action audit) }
    Add-UacpObservation -Id P05-validator -Passed $validatorBound -Proof @{ token = $productionValidatorToken; ipc = $submitted.data }
    $Script:ActiveAssertion = 'P05-reviewer'
    $diagnosticStopError = $null
    try {
        $review = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'review'; candidate_id = $candidateId }
    } finally {
        if ($InitialSubmissionDiagnostic) {
            try {
                [System.IO.File]::WriteAllText(
                    (Join-Path $Script:StateRoot 'authority-initial-submission-diagnostic-stop'), '')
            } catch {
                $message = 'Authority request diagnostic stop marker failed: ' + $_.Exception.Message
                $diagnosticStopError = $message
                $Script:Journal.errors += $message
                Write-Warning $message
            }
        }
    }
    if ($diagnosticStopError) { throw $diagnosticStopError }
    Add-UacpObservation -Id P05-reviewer -Passed $true -Proof @{ token = $review.token; ipc = $review.data }
    Add-UacpObservation -Id P08-approve -Passed $true -Proof @{ token = $review.token; ipc = $review.data.approve }
    $Script:ActiveAssertion = 'P08-publish'
    $containment = Invoke-UacpProbe -Role consumer -Plan @{ action = 'containment'; scratch = (Join-Path $Script:ScratchRoot 'consumer') }
    foreach ($operation in @('publish', 'execute', 'worker')) { Add-UacpObservation -Id ('P08-' + $operation) -Passed $true -Proof @{ token = $containment.token; ipc = $containment.data } }
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other')) {
        $Script:ActiveAssertion = 'P02-' + $role
        $tokenProbe = Invoke-UacpProbe -Role $role -Plan @{ action = 'request'; channel = 'submission'; request = @{ operation = 'status'; candidate_id = $candidateId }; expect = $(if ($role -eq 'consumer') { 'accepted' } else { 'refused' }) }
        Add-UacpObservation -Id ('P02-' + $role) -Passed $true -Proof @{ token = $tokenProbe.token }
        if ($role -eq 'other') { Add-UacpObservation -Id P05-wrong-owner -Passed $true -Proof @{ token = $tokenProbe.token; ipc = $tokenProbe.data } }
    }
    foreach ($case in @(@('P05-wrong-role', 'reviewer', @{ operation = 'review_report'; candidate_id = $candidateId }), @('P05-forged-identity', 'submission', @{ operation = 'status'; candidate_id = $candidateId; sid = $Script:Identities.reviewer }))) {
        $Script:ActiveAssertion = $case[0]
        $probe = Invoke-UacpProbe -Role consumer -Plan @{ action = 'request'; channel = $case[1]; request = $case[2]; expect = 'refused' }
        Add-UacpObservation -Id $case[0] -Passed $true -Proof @{ token = $probe.token; ipc = $probe.data }
    }
    foreach ($channel in @('submission', 'reviewer', 'validator')) {
        $id = 'P05-unconfigured-' + $channel
        $Script:ActiveAssertion = $id
        $request = if ($channel -eq 'submission') { @{ operation = 'status'; candidate_id = $candidateId } }
                   elseif ($channel -eq 'reviewer') { @{ operation = 'review_report'; candidate_id = $candidateId } }
                   else { @{ operation = 'claim' } }
        $denied = Invoke-UacpProbe -Role unconfigured -Plan @{ action = 'unconfigured'; channel = $channel; request = $request }
        $nativeDenial = $denied.data.reply.stage -eq 'connect' -and $denied.data.reply.winerror -eq 5 -and -not $denied.data.reply.request_sent
        Add-UacpObservation -Id $id -Passed $nativeDenial -Proof @{ token = $denied.token; ipc = $denied.data }
        if ($channel -eq 'submission') { Add-UacpObservation -Id P02-unconfigured -Passed $true -Proof @{ token = $denied.token } }
    }
    $Script:ActiveAssertion = 'P05-cross-reviewer-challenge'
    $authorizedOther = Invoke-UacpProbe -Role reviewer_other -Plan @{ action = 'prepare_review'; candidate_id = $candidateId }
    $preparedOwner = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'prepare_review'; candidate_id = $candidateId }
    $scope = @{ candidate_id = $candidateId; challenge_id = $preparedOwner.data.prepared.challenge_id }
    $beforeReview = Get-UacpAdministrativeProbe -Action review_state -Details $scope
    $foreignReview = Invoke-UacpProbe -Role reviewer_other -Plan @{ action = 'request'; channel = 'reviewer'; request = $preparedOwner.data.request; expect = 'refused' }
    $rejectedReview = Get-UacpAdministrativeProbe -Action review_state -Details $scope
    $bindingError = 'Review challenge is stale, consumed or does not match the reviewer/report'
    if ($foreignReview.data.reply.response.ok -ne $false -or $foreignReview.data.reply.response.error -cne $bindingError -or
        ($beforeReview | ConvertTo-Json -Compress -Depth 20) -cne ($rejectedReview | ConvertTo-Json -Compress -Depth 20)) {
        throw 'Reviewer B did not reject without changing the exact challenge and decision records'
    }
    $ownerReview = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'request'; channel = 'reviewer'; request = $preparedOwner.data.request; expect = 'accepted' }
    $afterReview = Get-UacpAdministrativeProbe -Action review_state -Details $scope
    $bindingProof = @{
        owner_sid = $Script:Identities.reviewer; other_sid = $Script:Identities.reviewer_other;
        owner_token = $preparedOwner.token; other_token = $foreignReview.token;
        owner_submission_token = $ownerReview.token; other_authorized_token = $authorizedOther.token;
        prepared = $preparedOwner.data.prepared; authorized_other = $authorizedOther.data.prepared;
        request = $preparedOwner.data.request; foreign_reply = $foreignReview.data.reply; owner_reply = $ownerReview.data.reply;
        before = $beforeReview; rejected = $rejectedReview; after = $afterReview
    }
    $bindingCheck = Get-UacpAdministrativeProbe -Action review_binding -Details $bindingProof
    Add-UacpObservation -Id P05-cross-reviewer-challenge -Passed ([bool]$bindingCheck.passed) -Proof @{
        token = $foreignReview.token;
        ipc = $bindingProof; audit = @{ before = $beforeReview; rejected = $rejectedReview; after = $afterReview }
    }
    $Script:ActiveAssertion = 'sidecar_setup'
    $productionAuthorityToken = [UacpAcceptanceNative]::Observe([int]$authority.pid)
    Stop-UacpService -Name UACPValidator
    Stop-UacpService -Name UACPAuthority
    $privateFiles = @((Join-Path $Script:StateRoot 'authority.sqlite3'), (Join-Path $Script:StateRoot ('inventories\' + $candidateId + '\candidate.py')))
    $sidecarPrefix = 'Global\UACP.Acceptance.' + $Script:Nonce + '.sidecars'
    $sidecarStart = New-UacpGate -Name ($sidecarPrefix + '.start') -ExtraAces ('(A;;0x100000;;;' + $Script:Identities.authority + ')')
    $sidecarReady = New-UacpGate -Name ($sidecarPrefix + '.ready') -ExtraAces ('(A;;0x2;;;' + $Script:Identities.authority + ')')
    $sidecarStop = New-UacpGate -Name ($sidecarPrefix + '.stop') -ExtraAces ('(A;;0x100000;;;' + $Script:Identities.authority + ')')
    $sidecarControl = Join-Path $Script:PlanRoot 'authority-sidecar.json'
    $Script:SidecarOutput = Join-Path $Script:ScratchRoot 'authority\sidecar.json'
    Write-UacpJson -Path $sidecarControl -Value @{ action = 'sidecars'; service_sid = $Script:Identities.authority; start = ($sidecarPrefix + '.start'); ready = ($sidecarPrefix + '.ready'); stop = ($sidecarPrefix + '.stop') }
    [UacpAcceptanceNative]::Configure('UACPAuthority', ('"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') + '" authority_sidecar --control "' + $sidecarControl + '" --output "' + $Script:SidecarOutput + '"'))
    [UacpAcceptanceNative]::Configure('UACPValidator', ('"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') + '" validator --control "' + $validatorControl + '" --output "' + $Script:ValidatorOutput + '"'))
    $authority = Start-UacpService -Name UACPAuthority
    Start-UacpService -Name UACPValidator | Out-Null
    $startupReceipt = Wait-UacpStartupQueryEvidence -AuthorityPid ([int]$authority.pid) -TimeoutSeconds 30
    if ($startupReceipt.status -ne 'passed') { throw 'Authority query setup failed in sidecar host' }
    $sidecarStart.Signal()
    if (-not $sidecarReady.Wait(5000)) { throw 'Actual Authority-token SQLite sidecars did not become ready' }
    $sidecarReceipt = Get-Content -LiteralPath $Script:SidecarOutput -Raw -ErrorAction Stop | ConvertFrom-Json
    $sidecarAuthorityToken = [UacpAcceptanceNative]::Observe([int]$authority.pid)
    if ($sidecarReceipt.token.sid -ne $sidecarAuthorityToken.sid -or $sidecarReceipt.token.pid -ne $authority.pid -or
        $sidecarAuthorityToken.sid -ne $Script:Identities.authority) { throw 'SQLite sidecar Authority identity mismatch' }
    Assert-UacpServiceTokenEquivalent -Expected $productionAuthorityToken -Actual $sidecarAuthorityToken
    $privateFiles += @((Join-Path $Script:StateRoot 'acceptance-sidecar.sqlite3-wal'), (Join-Path $Script:StateRoot 'acceptance-sidecar.sqlite3-shm'))
    $privateHashes = @($privateFiles | ForEach-Object { Get-UacpIntegrityHash -LiteralPath $_ })
    foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured', 'validator')) {
        $Script:ActiveAssertion = 'P03-' + $role
        $private = Invoke-UacpProbe -Role $role -Plan @{ action = 'access'; files = $privateFiles; directories = @((Join-Path $Script:StateRoot 'inventories')); read_control = $configPath }
        $afterHashes = @($privateFiles | ForEach-Object { Get-UacpIntegrityHash -LiteralPath $_ })
        Add-UacpObservation -Id ('P03-' + $role) -Passed (($privateHashes.Hash -join ',') -ceq ($afterHashes.Hash -join ',')) -Proof @{ token = $private.token; access = $private.data; audit = @{ authority = (Get-UacpAdministrativeProbe -Action audit); before_hashes = $privateHashes; after_hashes = $afterHashes; sidecars = 'auxiliary_native_transaction'; sidecar_token = $sidecarReceipt.token; production_authority_token = $productionAuthorityToken; fixture_authority_token = $sidecarAuthorityToken } }
        $codeFile = Join-Path $Script:InstallRoot 'Python\Lib\site-packages\universal_agent_control_plane\authority_windows.py'
        $Script:ActiveAssertion = 'P04-' + $role
        $code = Invoke-UacpProbe -Role $role -Plan @{ action = 'access'; deny_read = $false; authentication = ($role -ne 'unconfigured'); server_pid = [int]$authority.pid; files = @($codeFile, $configPath); services = @('UACPAuthority', 'UACPValidator'); read_control = $configPath }
        Add-UacpObservation -Id ('P04-' + $role) -Passed $true -Proof @{ token = $code.token; access = $code.data }
    }
    $sidecarStop.Signal()
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $sidecarReceipt = Get-Content -LiteralPath $Script:SidecarOutput -Raw -ErrorAction Stop | ConvertFrom-Json
        if ($sidecarReceipt.phase -in @('completed', 'failed')) { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    Write-UacpJson -Path (Join-Path $EvidenceRoot 'sidecar-fixture.json') -Value $sidecarReceipt
    if ($sidecarReceipt.phase -ne 'completed' -or -not $sidecarReceipt.result.passed) { throw 'SQLite sidecar fixture did not complete successfully' }
    # Production fake-endpoint/squatting checks happen before controlled service reconfiguration.
    Stop-UacpService -Name UACPValidator; Stop-UacpService -Name UACPAuthority
    [UacpAcceptanceNative]::Configure('UACPAuthority', ('"' + $Script:Python + '" -I -B -m universal_agent_control_plane.authority_windows service-host authority'))
    [UacpAcceptanceNative]::Configure('UACPValidator', ('"' + $Script:Python + '" -I -B -m universal_agent_control_plane.authority_windows service-host validator'))
    $Script:ActiveAssertion = 'P06-server-identity'
    $fakePrefix = 'Global\UACP.Acceptance.' + $Script:Nonce + '.fake'
    $fakeReady = New-UacpGate -Name ($fakePrefix + '.ready') -ExtraAces ('(A;;0x2;;;' + $Script:Identities.other + ')')
    $fakeStop = New-UacpGate -Name ($fakePrefix + '.stop') -ExtraAces ('(A;;0x100000;;;' + $Script:Identities.other + ')')
    $fake = Start-UacpProbe -Role other -Plan @{
        action = 'fake'; server_sid = $Script:Identities.other;
        client_sid = $Script:Identities.consumer; ready = ($fakePrefix + '.ready');
        stop = ($fakePrefix + '.stop')
    }
    Wait-UacpFakeEndpointReady -Gate $fakeReady -Probe $fake
    $forged = Invoke-UacpProbe -Role consumer -Plan @{ action = 'request'; channel = 'submission'; request = @{ operation = 'status'; candidate_id = $candidateId }; expect = 'refused' }
    $squatFailed = $false
    try { Start-UacpService -Name UACPAuthority | Out-Null }
    catch { Write-Warning $_.Exception.Message; $squatFailed = [UacpAcceptanceNative]::State('UACPAuthority').state -eq 1 }
    $squatDeadline = [DateTime]::UtcNow.AddSeconds(10)
    while (-not $squatFailed -and [DateTime]::UtcNow -lt $squatDeadline) {
        $squatFailed = [UacpAcceptanceNative]::State('UACPAuthority').state -eq 1
        Start-Sleep -Milliseconds 100
    }
    if ($squatFailed) {
        $squatStop = Stop-UacpService -Name UACPAuthority
        if (-not $squatStop.process_exited) { throw 'Squatting service process exit was not witnessed' }
    }
    $fakeStop.Signal()
    $fakeResult = Receive-UacpProbe -Probe $fake
    $identityRejected = Test-UacpP06IdentityProof -ClientReply $forged.data.reply -FakeResult $fakeResult `
        -IntendedServerSid $Script:Identities.other -ConsumerSid $Script:Identities.consumer
    Add-UacpObservation -Id P06-server-identity -Passed $identityRejected -Proof @{ token = $forged.token; ipc = @($forged.data, $fakeResult.data); scm = @{ state = [UacpAcceptanceNative]::State('UACPAuthority'); fake_query_descriptors = $fakeResult.data.security } }
    Add-UacpObservation -Id P06-squat -Passed $squatFailed -Proof @{ token = $fakeResult.token; scm = [UacpAcceptanceNative]::State('UACPAuthority') }
    Start-UacpService -Name UACPAuthority | Out-Null
    Start-UacpService -Name UACPValidator | Out-Null
    $Script:ActiveAssertion = 'P06-restart'
    $restart = Invoke-UacpProbe -Role consumer -Plan @{ action = 'request'; channel = 'submission'; request = @{ operation = 'status'; candidate_id = $candidateId }; expect = 'accepted' }
    Add-UacpObservation -Id P06-restart -Passed $true -Proof @{ token = $restart.token; ipc = $restart.data; scm = [UacpAcceptanceNative]::State('UACPAuthority') }
    $Script:ProductionPassed = $true
    Stop-UacpService -Name UACPValidator; Stop-UacpService -Name UACPAuthority
    $Script:TracePath = Join-Path $Script:ScratchRoot 'authority\trace.jsonl'
    $validatorOutput = $Script:ValidatorOutput
    [UacpAcceptanceNative]::Configure('UACPAuthority', ('"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') + '" authority --control "' + $Script:AuthorityControl + '" --output "' + $Script:TracePath + '"'))
    [UacpAcceptanceNative]::Configure('UACPValidator', ('"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') + '" validator --control "' + $validatorControl + '" --output "' + $validatorOutput + '"'))
    Write-UacpJson -Path $validatorControl -Value @{ case_id = 'idle' }
    $Script:ActiveAssertion = 'N03-challenge-replay'
    $Script:TraceOwnerPid = (Start-UacpService -Name UACPAuthority).pid
    Start-UacpService -Name UACPValidator | Out-Null
    $binding = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'review'; candidate_id = $candidateId }
    Add-UacpObservation -Id N03-challenge-replay -Passed $true -Proof @{ token = $binding.token; ipc = $binding.data; audit = (Get-UacpAdministrativeProbe -Action audit) }
    $Script:ActiveAssertion = 'N03-evidence-binding'
    $requestValidation = Invoke-UacpProbe -Role consumer -Plan @{ action = 'request'; channel = 'submission'; request = @{ operation = 'validate'; candidate_id = $candidateId }; expect = 'accepted' }
    $evidence = Invoke-UacpValidatorHostProbe -Plan @{ action = 'evidence' }
    if ($evidence.data.job_id -ne $requestValidation.data.reply.response.result.job_id) { throw 'Controlled Validator claimed a different validation job' }
    foreach ($id in @('N03-evidence-binding', 'N03-evidence-replay')) { Add-UacpObservation -Id $id -Passed $true -Proof @{ token = $evidence.token; ipc = $evidence.data; audit = (Get-UacpAdministrativeProbe -Action audit) } }
    $stale = $binding.data.fresh
    $Script:ActiveAssertion = 'N03-challenge-binding'
    $staleReply = Invoke-UacpProbe -Role reviewer -Plan @{ action = 'request'; channel = 'reviewer'; request = @{ operation = 'review'; candidate_id = $candidateId; challenge_id = $stale.challenge_id; report_digest = $stale.report_digest; decision = 'RequestChanges'; reason = 'stale synthetic review' }; expect = 'refused' }
    Add-UacpObservation -Id N03-challenge-binding -Passed $true -Proof @{ token = $staleReply.token; ipc = @($binding.data.wrong, $staleReply.data); audit = (Get-UacpAdministrativeProbe -Action audit) }
    Invoke-UacpControlledCase -Id N01-normal -Mode normal -CandidateId $candidateId -HealthCandidate $candidateId
    Invoke-UacpProbe -Role reviewer -Plan @{ action = 'bulk'; candidate_id = $candidateId; size = 'partial' } | Out-Null
    Invoke-UacpControlledCase -Id N01-partial -Mode partial -CandidateId $candidateId -HealthCandidate $candidateId
    Invoke-UacpControlledCase -Id N02-read -Mode deadline-read -CandidateId $candidateId -HealthCandidate $candidateId
    Invoke-UacpControlledCase -Id N02-write -Mode deadline-write -CandidateId $candidateId -HealthCandidate $candidateId
    # A separate small candidate remains usable after the first report becomes oversized.
    Stop-UacpService -Name UACPValidator
    [UacpAcceptanceNative]::Configure('UACPValidator', ('"' + $Script:Python + '" -I -B -m universal_agent_control_plane.authority_windows service-host validator'))
    Start-UacpService -Name UACPValidator | Out-Null
    $small = Invoke-UacpProbe -Role consumer -Plan @{ action = 'submission' }
    Stop-UacpService -Name UACPValidator
    [UacpAcceptanceNative]::Configure('UACPValidator', ('"' + $Script:Python + '" -I -B "' + (Join-Path $Script:HelperRoot 'native_service_host.py') + '" validator --control "' + $validatorControl + '" --output "' + $validatorOutput + '"'))
    Write-UacpJson -Path $validatorControl -Value @{ case_id = 'idle' }
    Start-UacpService -Name UACPValidator | Out-Null
    Invoke-UacpProbe -Role reviewer -Plan @{ action = 'bulk'; candidate_id = $candidateId; size = 'oversized' } | Out-Null
    Invoke-UacpControlledCase -Id N01-fallback -Mode fallback -CandidateId $candidateId -HealthCandidate $small.data.candidate_id
    $sourceAfter = Get-UacpAdministrativeProbe -Action snapshot
    if (($sourceAfter.source.files | ConvertTo-Json -Compress -Depth 5) -cne ($Script:SourceBefore.files | ConvertTo-Json -Compress -Depth 5)) { throw 'Production installed source changed during tests' }
    }
}
catch {
    $message = $_.Exception.Message
    $cause = $_.Exception
    while ($cause.InnerException) { $cause = $cause.InnerException }
    if ($cause -is [System.ComponentModel.Win32Exception]) { $message += '; winerror=' + $cause.NativeErrorCode }
    $Script:EvidenceInitializationError = if (-not $Script:EvidenceInitialized) { $message } else { $null }
    Write-Error -Message $message -ErrorAction Continue
    $Script:Journal.errors += $message
    if ($Script:ActiveAssertion -eq 'native_query_setup') {
        $Script:SetupDiagnostic.phase = 'authority_service_owned_query_setup'
        $Script:SetupDiagnostic.original_error = $message
        Capture-UacpStartupQueryEvidence -OriginalError $message
    }
    Resolve-UacpFailureAttribution -Rows $Script:Rows -ActiveAssertion $Script:ActiveAssertion `
        -Message $message -Authorized ([bool]$AuthorizeRunnerProvisioning)
}
finally {
    $cleanup = @{ services = @(); processes = @(); resources = @(); errors = @(); service_errors = @(); process_errors = @(); resource_errors = @() }
    $initialDiagnostic = @{ enabled = [bool]$InitialSubmissionDiagnostic; before_stop = $null; after_stop = $null }
    if ($InitialSubmissionDiagnostic -and $Script:AdmissionPassed -and $Script:EvidenceInitialized) {
        $stateRootOwned = @($Script:Journal.roots | Where-Object {
            $_.created -and $_.path -eq $Script:StateRoot
        }).Count -gt 0
        if ($stateRootOwned) {
            try {
                $diagnosticMarker = Join-Path $Script:StateRoot 'authority-initial-submission-diagnostic-stop'
                if (-not (Test-Path -LiteralPath $diagnosticMarker)) {
                    [System.IO.File]::WriteAllText($diagnosticMarker, '')
                }
            } catch {
                $message = 'Authority request diagnostic fallback stop marker failed: ' + $_.Exception.Message
                $cleanup.errors += $message
                Write-Warning $message
            }
        }
        try {
            $initialDiagnostic.before_stop = Copy-UacpInitialSubmissionDiagnostic `
                -StateRoot $Script:StateRoot -EvidenceRoot $EvidenceRoot -Phase 'before-stop'
        } catch {
            $initialDiagnostic.before_stop = @{ status = 'incomplete'; retained = $null; errors = @($_.Exception.Message) }
        }
    }
    if ($Script:AdmissionPassed -and $Script:EvidenceInitialized -and -not $FourCaseReproduction) {
        $originalError = if ($Script:Journal.errors.Count -gt 0) {
            [string]$Script:Journal.errors[-1]
        } else {
            $null
        }
        try {
            $pipeSecurity = Capture-UacpPipeSecurityEvidence -OriginalError $originalError
            foreach ($error in @($pipeSecurity.errors)) {
                $cleanup.errors += $error
                Write-Warning $error
            }
        } catch {
            $message = 'Final pipe security evidence retention failed: ' + $_.Exception.Message
            $Script:Journal.errors += $message
            $cleanup.errors += $message
            Write-Warning $message
        }
    }
    foreach ($gate in $Script:Events) {
        try { $gate.Signal() }
        catch { $cleanup.process_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
    }
    foreach ($entry in $Script:Journal.services) {
        if ($entry.created) {
            $stopResult = $null
            try {
                $stopResult = Stop-UacpService -Name $entry.name
                $cleanup.services += $stopResult
                if (-not $FourCaseReproduction -and -not $stopResult.process_exited) {
                    throw "Service $($entry.name) process exit was not witnessed"
                }
            } catch {
                $message = "Service $($entry.name) cleanup failed: " + $_.Exception.Message
                if ($null -eq $stopResult) {
                    $cleanup.services += @{ name = $entry.name; stopped = $false; process_exited = $false; error = $message }
                }
                $cleanup.service_errors += $message; $cleanup.errors += $message; Write-Warning $message
            }
        }
        if ($Script:SidecarOutput -and (Test-Path -LiteralPath $Script:SidecarOutput)) {
            try { Copy-Item -LiteralPath $Script:SidecarOutput -Destination (Join-Path $EvidenceRoot 'sidecar-fixture.json') -ErrorAction Stop }
            catch {
                $message = 'Sidecar fixture evidence retention failed: ' + $_.Exception.Message
                $cleanup.errors += $message; $Script:Journal.errors += $message; Write-Warning $message
            }
        }
    }
    $traceEvidence = $null
    if ($Script:TracePath) {
        # Read every artifact independently after service shutdown; no one failure suppresses the rest.
        $traceEvidence = Copy-UacpControlledTraceEvidence -TracePath $Script:TracePath `
            -EvidenceRoot $EvidenceRoot -ExpectedPid $Script:TraceOwnerPid
        foreach ($message in @($traceEvidence.errors)) {
            $Script:Journal.errors += $message; $cleanup.errors += $message; Write-Warning $message
        }
    }
    if ($InitialSubmissionDiagnostic -and $Script:AdmissionPassed -and $Script:EvidenceInitialized) {
        try {
            $initialDiagnostic.after_stop = Copy-UacpInitialSubmissionDiagnostic `
                -StateRoot $Script:StateRoot -EvidenceRoot $EvidenceRoot -Phase 'after-stop'
        } catch {
            $initialDiagnostic.after_stop = @{ status = 'incomplete'; retained = $null; errors = @($_.Exception.Message) }
        }
        if ($null -eq $initialDiagnostic.before_stop.retained) {
            $message = 'Initial submission diagnostic pre-stop snapshot was not retained'
            $cleanup.errors += $message; $Script:Journal.errors += $message
            Write-Warning $message
        }
        if ($initialDiagnostic.after_stop.status -ne 'complete') {
            $message = 'Initial submission diagnostic evidence is incomplete: ' + ($initialDiagnostic.after_stop.errors -join ' | ')
            $cleanup.errors += $message; $Script:Journal.errors += $message
            Write-Warning $message
        }
        try { Write-UacpJson -Path (Join-Path $EvidenceRoot 'initial-submission-diagnostic-status.json') -Value $initialDiagnostic }
        catch {
            $message = 'Initial submission diagnostic status retention failed: ' + $_.Exception.Message
            $cleanup.errors += $message; $Script:Journal.errors += $message
            Write-Warning $message
        }
    }
    if ($FourCaseReproduction) {
        $witnessPid = 0
        if ($null -ne $Script:FourCaseReport -and $Script:FourCaseReport.ContainsKey('service_state')) {
            $witnessPid = [int]$Script:FourCaseReport.service_state.pid
        }
        $cleanup.diagnostic_service_exit = Complete-UacpFourCaseExitWitness `
            -Witness $Script:FourCaseExitWitness -ExpectedPid $witnessPid
        if ($cleanup.diagnostic_service_exit.status -ne 'exited' -or
            $cleanup.diagnostic_service_exit.handle_close -ne 'closed') {
            $message = 'Diagnostic service process exit witness was not confirmed and closed'
            $cleanup.service_errors += $message; $cleanup.errors += $message
            Write-Warning $message
        }
    }
    foreach ($child in $Script:Launches) {
        $processRecord = @{ pid = $child.pid; exited = $false; surviving = $false; survival_unknown = $true }
        try {
            if ($child.Alive()) {
                $stateBefore = $child.CleanupState
                try {
                    if (-not $stateBefore.launchFailed) { $child.Wait(30000) | Out-Null }
                    elseif ($FourCaseReproduction) { throw 'Diagnostic child launch failed; process retained without forced termination' }
                    else { $child.Terminate(); $Script:ForcedTermination = $true }
                } catch {
                    $cleanup.process_errors += $_.Exception.Message
                    $cleanup.errors += $_.Exception.Message
                    Write-Warning $_.Exception.Message
                    if ($stateBefore.launchFailed -or $FourCaseReproduction) { throw }
                    try {
                        $child.Terminate()
                        $Script:ForcedTermination = $true
                    } catch {
                        $cleanup.process_errors += $_.Exception.Message
                        $cleanup.errors += $_.Exception.Message
                        Write-Warning $_.Exception.Message
                    }
                }
            }
        } catch { $cleanup.process_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
        finally {
            try { $child.Dispose() }
            catch { $cleanup.process_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
            $state = $child.CleanupState
            $processRecord.exited = $state.aliveQuerySucceeded -and -not $state.alive
            $processRecord.surviving = $state.surviving
            $processRecord.survival_unknown = $state.survivalUnknown
            $processRecord.cleanup = $state
            $cleanup.processes += $processRecord
            foreach ($error in @($state.errors)) {
                if ($cleanup.process_errors -notcontains $error) {
                    $cleanup.process_errors += $error
                    $cleanup.errors += $error
                }
            }
        }
    }
    foreach ($gate in $Script:Events) {
        try { $gate.Dispose() }
        catch { $cleanup.process_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
    }
    if ($FourCaseReproduction -and $null -ne $Script:FourCaseReport -and $Script:ScratchRoot) {
        $Script:FourCaseReport.progress = @()
        foreach ($role in @('consumer', 'unconfigured')) {
            $path = Join-Path (Join-Path $Script:ScratchRoot $role) 'four-case-progress.json'
            if (Test-Path -LiteralPath $path -PathType Leaf) {
                try {
                    $progress = Get-Content -LiteralPath $path -Raw -ErrorAction Stop | ConvertFrom-Json
                    $Script:FourCaseReport.progress += @{ role = $role; diagnostic = $progress }
                } catch {
                    $message = 'Diagnostic progress retention failed for ' + $role + ': ' + $_.Exception.Message
                    $cleanup.errors += $message; $cleanup.resource_errors += $message; Write-Warning $message
                }
            }
        }
    }
    $retainOwnedResources = $false
    if ($FourCaseReproduction) {
        $exit = $cleanup.diagnostic_service_exit
        $retainOwnedResources = ($exit.status -ne 'exited' -or $exit.pid -ne $witnessPid -or
            $exit.handle_close -ne 'closed' -or @($cleanup.processes | Where-Object { -not $_.exited }).Count -gt 0)
    } else {
        $retainOwnedResources = ($cleanup.service_errors.Count -gt 0 -or
            @($cleanup.processes | Where-Object { -not $_.exited }).Count -gt 0)
    }
    if ($retainOwnedResources) {
        $message = 'Run-owned services, accounts, and roots retained because process exit is unconfirmed'
        $cleanup.resource_errors += $message; $cleanup.errors += $message; Write-Warning $message
    }
    foreach ($entry in $Script:Journal.services) {
        if ($entry.created) {
            if ($retainOwnedResources) {
                $role = if ($entry.name -eq 'UACPAuthority') { 'authority' } else { 'validator' }
                $cleanup.resources += @{ service = $entry.name; sid = $Script:Identities[$role]; created = $true;
                    disposition = 'retained'; reason = 'process_exit_unconfirmed' }
                continue
            }
            try {
                [UacpAcceptanceNative]::Remove($entry.name)
                $end = [DateTime]::UtcNow.AddSeconds(30)
                while (Get-Service -Name $entry.name -ErrorAction SilentlyContinue) {
                    if ([DateTime]::UtcNow -ge $end) { throw 'Owned SCM entry not removed' }; Start-Sleep -Milliseconds 100
                }
                $cleanup.resources += @{ service = $entry.name; absent = $true }
            } catch { $cleanup.resource_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
        }
    }
    foreach ($entry in $Script:Journal.users) {
        if ($entry.created) {
            if ($retainOwnedResources) {
                $cleanup.resources += @{ name = $entry.name; role = $entry.role; sid = $entry.sid; created = $true;
                    disposition = 'retained'; reason = 'process_exit_unconfirmed' }
                continue
            }
            try {
                $user = Get-LocalUser -Name $entry.name -ErrorAction Stop
                if ($user.SID.Value -ne $entry.sid) { throw 'Cleanup account ownership mismatch' }
                Remove-LocalUser -SID $user.SID -ErrorAction Stop
                if (Get-LocalUser -Name $entry.name -ErrorAction SilentlyContinue) { throw 'Owned account remains' }
                $cleanup.resources += @{ role = $entry.role; sid = $entry.sid; absent = $true }
            } catch { $cleanup.resource_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
        }
    }
    foreach ($credential in $Script:Credentials.Values) { $credential.Password.Dispose() }
    foreach ($entry in @($Script:Journal.roots | Select-Object -Last 4)) {
        if ($entry.created) {
            if ($retainOwnedResources) {
                $cleanup.resources += @{ path = $entry.path; created = $true; disposition = 'retained';
                    reason = 'process_exit_unconfirmed' }
                continue
            }
            if ($InitialSubmissionDiagnostic -and $Script:AdmissionPassed -and $Script:EvidenceInitialized -and
                $entry.path -eq $Script:StateRoot -and $null -eq $initialDiagnostic.after_stop.retained) {
                $message = 'State root retained because the after-stop diagnostic snapshot was not retained'
                $cleanup.resources += @{ path = $entry.path; created = $true; disposition = 'retained';
                    reason = 'diagnostic_snapshot_not_retained' }
                $cleanup.resource_errors += $message; $cleanup.errors += $message
                Write-Warning $message
                continue
            }
            if ($Script:TracePath -and $entry.path -eq $Script:ScratchRoot -and
                ($null -eq $traceEvidence -or -not $traceEvidence.complete)) {
                $message = 'Scratch root retained because controlled trace evidence is incomplete'
                $traceStatusPath = if ($null -ne $traceEvidence) { $traceEvidence.status_path }
                                   else { [IO.Path]::ChangeExtension($Script:TracePath, 'status.json') }
                $cleanup.resources += @{
                    path = $entry.path; created = $true; disposition = 'retained';
                    reason = 'controlled_trace_evidence_incomplete';
                    trace_path = $Script:TracePath; status_path = $traceStatusPath
                }
                $cleanup.resource_errors += $message; $cleanup.errors += $message
                Write-Warning $message
                continue
            }
            try {
                if ($PSCmdlet.ShouldProcess($entry.path, 'Remove verified run-owned location')) {
                    if ((Get-Item -LiteralPath $entry.path -Force -ErrorAction Stop).Attributes -band [System.IO.FileAttributes]::ReparsePoint) { throw 'Cleanup root is a reparse point' }
                    if (@(Get-ChildItem -LiteralPath $entry.path -Recurse -Force -ErrorAction Stop | Where-Object { $_.Attributes -band [System.IO.FileAttributes]::ReparsePoint }).Count -gt 0) { throw 'Cleanup descendants contain a reparse point' }
                    Remove-Item -LiteralPath $entry.path -Recurse -Force -ErrorAction Stop
                    if (Test-Path -LiteralPath $entry.path) { throw 'Owned location remains' }
                    $cleanup.resources += @{ path = $entry.path; absent = $true }
                }
            } catch { $cleanup.resource_errors += $_.Exception.Message; $cleanup.errors += $_.Exception.Message; Write-Warning $_.Exception.Message }
        }
    }
    if ($Script:AdmissionPassed -and $Script:EvidenceInitialized) {
        if ($FourCaseReproduction) {
            try { Save-UacpJournal }
            catch {
                $message = 'Final diagnostic journal retention failed: ' + $_.Exception.Message
                $Script:Journal.errors += $message; $cleanup.errors += $message; Write-Warning $message
            }
            try { Write-UacpJson -Path (Join-Path $EvidenceRoot 'cleanup.json') -Value $cleanup }
            catch {
                $message = 'Diagnostic cleanup evidence retention failed: ' + $_.Exception.Message
                $Script:Journal.errors += $message; $cleanup.errors += $message; Write-Warning $message
            }
            try {
                if ($null -eq $Script:FourCaseReport) {
                    $Script:FourCaseReport = @{ kind = 'four-case-reproduction'; acceptance_verdict = 'not evaluated'; status = 'incomplete'; errors = @() }
                }
                $Script:FourCaseReport.cleanup = $cleanup
                if ($Script:FourCaseReport.ContainsKey('server_ready')) {
                    $problems = @(Get-UacpFourCaseProblems -Report $Script:FourCaseReport -Cleanup $cleanup)
                    if ($Script:Journal.errors.Count -gt 0) { $problems += 'Coordinator journal errors' }
                    $Script:FourCaseReport.validation_errors = $problems
                    if ($problems.Count -eq 0) { $Script:FourCaseReport.status = 'complete' }
                    else { $Script:Journal.errors += 'Four-case evidence is incomplete' }
                }
                $Script:FourCaseReport.journal_errors = $Script:Journal.errors
                Write-UacpJson -Path (Join-Path $EvidenceRoot 'four-case-report.json') -Value $Script:FourCaseReport
            } catch {
                $message = 'Final diagnostic evidence retention failed: ' + $_.Exception.Message
                $Script:Journal.errors += $message; $cleanup.errors += $message; Write-Warning $message
            }
        } else {
            Save-UacpFinalEvidence -Cleanup $cleanup -EvidenceRoot $EvidenceRoot -ReviewedSha $ReviewedSha
        }
    } elseif ($Script:AdmissionPassed -and -not $Script:EvidenceInitialized) {
        if (-not [string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) {
            $initFailure = Join-Path $env:RUNNER_TEMP 'uacp-evidence-initialization-failure.json'
            try {
                @{ sha = $ReviewedSha; approved_source_revision = $Script:ApprovedSourceRevision;
                    baseline = $Script:HistoricalBaseline; outcome = 'blocked';
                    reason = $Script:EvidenceInitializationError } |
                    ConvertTo-Json -Depth 10 |
                    Set-Content -LiteralPath $initFailure -Encoding utf8 -ErrorAction Stop
            } catch {}
        }
    }
}
if ($Script:Journal.errors.Count -gt 0 -or $cleanup.errors.Count -gt 0 -or $Script:ForcedTermination) { exit 1 }
