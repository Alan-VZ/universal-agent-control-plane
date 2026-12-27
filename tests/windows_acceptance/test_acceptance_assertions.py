from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import FrameType, SimpleNamespace
from typing import Any, Iterator, TypedDict
from unittest.mock import Mock

import pytest

import acceptance_assertions as assertions
import native_service_host as host
import native_probe as probe
from universal_agent_control_plane import authority_windows as production

SHA = "1" * 40
APPROVED_SOURCE_REVISION = "23fce26804fd2491b03d541ab9fad25023de6371"


def resolve_pinned_source_revision(
    repository: Path, *, remote: str = "origin", timeout: float = 30.0,
) -> str:
    """Resolve the fixed approved source revision from the fixed repository remote."""
    if remote != "origin":
        raise RuntimeError("Pinned source resolution requires the origin remote")
    if timeout <= 0:
        raise RuntimeError("Pinned source resolution requires a positive timeout")

    def inspect() -> subprocess.CompletedProcess[str] | None:
        try:
            result = subprocess.run(
                ["git", "-C", str(repository), "cat-file", "-t", APPROVED_SOURCE_REVISION],
                capture_output=True, text=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(f"Pinned commit inspection failed: {error}") from error
        if result.returncode == 0:
            return result
        return None

    inspected = inspect()
    if inspected is not None and inspected.stdout.strip() != "commit":
        inspected = None
    if inspected is None:
        try:
            fetched = subprocess.run(
                ["git", "-C", str(repository), "fetch", "--no-tags", remote, APPROVED_SOURCE_REVISION],
                capture_output=True, text=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(f"Pinned commit fetch failed: {error}") from error
        if fetched.returncode != 0:
            raise RuntimeError(
                "Pinned commit fetch failed: " +
                (fetched.stderr.strip() or fetched.stdout.strip() or f"exit {fetched.returncode}")
            )
        inspected = inspect()
    if inspected is None:
        raise RuntimeError("Pinned approved source commit remains unresolved")
    resolved = subprocess.run(
        ["git", "-C", str(repository), "rev-parse", f"{APPROVED_SOURCE_REVISION}^{{commit}}"],
        capture_output=True, text=True, timeout=timeout, check=False,
    )
    if resolved.returncode != 0:
        raise RuntimeError("Pinned approved source commit could not be resolved")
    return resolved.stdout.strip()

POWERSHELL_HELPERS = r"""
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
foreach ($commandName in @('Get-Acl', 'Get-FileHash', 'Get-Content', 'Set-Content',
    'ConvertTo-Json', 'ConvertFrom-Json', 'Get-ChildItem', 'Join-Path', 'New-Object',
    'Select-Object', 'Where-Object', 'Write-Output', 'Stop-Process', 'Set-Acl',
    'Sort-Object', 'ForEach-Object')) {
    Get-Command -Name $commandName -ErrorAction Stop | Out-Null
}
$tokens = $null; $parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $env:UACP_TEST_COORDINATOR, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw ($parseErrors.Message -join '; ') }
$nativeAssignments = @($ast.FindAll({
    param($node)
    $node -is [System.Management.Automation.Language.AssignmentStatementAst] -and
        $node.Left.Extent.Text -ceq '$Script:NativeCode'
}, $true))
if ($nativeAssignments.Count -ne 1) { throw 'Expected one actual native source assignment' }
. ([scriptblock]::Create($nativeAssignments[0].Extent.Text))
Add-Type -TypeDefinition $Script:NativeCode -ErrorAction Stop
foreach ($scriptName in @(
    'HistoricalBaseline', 'ApprovedSourceRevision', 'SourceContract',
    'AdmissionPassed', 'EvidenceInitialized', 'EvidenceInitializationError',
    'SetupDiagnostic'
)) {
    $matches = @($ast.EndBlock.Statements | Where-Object {
        $_ -is [System.Management.Automation.Language.AssignmentStatementAst] -and
        $_.Left.Extent.Text -ceq ('$Script:' + $scriptName)
    })
    if ($matches.Count -ne 1) {
        throw "Expected exactly one top-level coordinator assignment for Script:$scriptName"
    }
    . ([scriptblock]::Create($matches[0].Extent.Text))
}
foreach ($name in $env:UACP_TEST_FUNCTIONS.Split(',')) {
    $topLevelNames = @($ast.EndBlock.Statements |
        Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] } |
        ForEach-Object { $_.Name })
    if ($topLevelNames -notcontains $name) {
        throw "Required coordinator startup helper is not top-level: $name"
    }
    $definitions = @($ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true))
    if ($definitions.Count -ne 1) { throw "Expected one actual helper definition: $name" }
    . ([scriptblock]::Create($definitions[0].Extent.Text))
}
$EvidenceRoot = $env:UACP_TEST_ROOT
$Script:InstallRoot = Join-Path $EvidenceRoot 'unused protected installation'
$Script:StateRoot = Join-Path $EvidenceRoot 'unused protected state'
"""

POWERSHELL_ACL_HELPERS = r"""
function Get-UacpAclSnapshot {
    <#.SYNOPSIS Captures queried owner, group and DACL evidence without changing permissions. #>
    [CmdletBinding()]
    [OutputType([hashtable])]
    param([string]$Path, [int]$Generation)
    $security = Get-Acl -LiteralPath $Path -ErrorAction Stop
    $descriptor = New-Object System.Security.AccessControl.RawSecurityDescriptor($security.Sddl)
    $entries = @()
    foreach ($ace in $descriptor.DiscretionaryAcl) {
        $entry = @{ index = $entries.Count; type = $ace.AceType.ToString(); flags = $ace.AceFlags.ToString();
            flags_value = [int]$ace.AceFlags; inherited = $ace.IsInherited;
            container_inherit = ([int]$ace.AceFlags -band [int][System.Security.AccessControl.AceFlags]::ContainerInherit) -ne 0;
            object_inherit = ([int]$ace.AceFlags -band [int][System.Security.AccessControl.AceFlags]::ObjectInherit) -ne 0;
            inherit_only = ([int]$ace.AceFlags -band [int][System.Security.AccessControl.AceFlags]::InheritOnly) -ne 0;
            no_propagate = ([int]$ace.AceFlags -band [int][System.Security.AccessControl.AceFlags]::NoPropagateInherit) -ne 0;
            access_mask = $null; access_mask_hex = $null; sid = $null }
        if ($ace -is [System.Security.AccessControl.KnownAce]) {
            $entry.access_mask = $ace.AccessMask
            $entry.access_mask_hex = '0x{0:X8}' -f $ace.AccessMask
            $entry.sid = $ace.SecurityIdentifier.Value
        }
        $bytes = New-Object byte[] $ace.BinaryLength
        $ace.GetBinaryForm($bytes, 0)
        $entry.binary_base64 = [Convert]::ToBase64String($bytes)
        $entries += $entry
    }
    return @{ generation = $Generation; sections = 'Owner,Group,Access; SACL not requested';
        raw_sddl = $security.Sddl;
        binary_base64 = [Convert]::ToBase64String($security.GetSecurityDescriptorBinaryForm());
        owner_sid = $descriptor.Owner.Value; group_sid = $descriptor.Group.Value;
        control_flags = $descriptor.ControlFlags.ToString(); control_flags_value = [int]$descriptor.ControlFlags;
        dacl_protected = $security.AreAccessRulesProtected; dacl_canonical = $security.AreAccessRulesCanonical;
        dacl_auto_inherited = ([int]$descriptor.ControlFlags -band [int][System.Security.AccessControl.ControlFlags]::DiscretionaryAclAutoInherited) -ne 0;
        dacl_auto_inherit_required = ([int]$descriptor.ControlFlags -band [int][System.Security.AccessControl.ControlFlags]::DiscretionaryAclAutoInheritRequired) -ne 0;
        dacl_entries = @($entries) }
}

function Get-UacpRuntimeSnapshot {
    <#.SYNOPSIS Captures runtime and filesystem versions; unavailable privileged queries stay explicit. #>
    [CmdletBinding()]
    [OutputType([hashtable])]
    param([string]$Path)
    $drive = New-Object System.IO.DriveInfo([System.IO.Path]::GetPathRoot($Path))
    $result = @{ powershell = $PSVersionTable.PSVersion.ToString(); edition = $PSVersionTable.PSEdition;
        clr = [Environment]::Version.ToString();
        framework = [System.Runtime.InteropServices.RuntimeInformation]::FrameworkDescription;
        os_version = [Environment]::OSVersion.Version.ToString();
        os_kernel_file_version = [System.Diagnostics.FileVersionInfo]::GetVersionInfo(
            (Join-Path $env:SystemRoot 'System32\ntoskrnl.exe')).FileVersion;
        filesystem = $drive.DriveFormat; drive_type = $drive.DriveType.ToString();
        filesystem_driver_version = $null; filesystem_version_query = @{ status = 'not applicable' } }
    if ($drive.DriveFormat -eq 'NTFS') {
        $result.filesystem_driver_version = [System.Diagnostics.FileVersionInfo]::GetVersionInfo(
            (Join-Path $env:SystemRoot 'System32\drivers\ntfs.sys')).FileVersion
        $query = @{ status = 'unavailable'; exit_code = $null; versions = @(); error = $null }
        $process = New-Object System.Diagnostics.Process
        try {
            $start = New-Object System.Diagnostics.ProcessStartInfo
            $start.FileName = Join-Path $env:SystemRoot 'System32\fsutil.exe'
            $start.Arguments = 'fsinfo ntfsinfo ' + $drive.Name.TrimEnd('\')
            $start.UseShellExecute = $false; $start.CreateNoWindow = $true
            $start.RedirectStandardOutput = $true; $start.RedirectStandardError = $true
            $process.StartInfo = $start
            if (-not $process.Start()) { throw 'Read-only filesystem query did not start' }
            if (-not $process.WaitForExit(5000)) {
                Stop-Process -Id $process.Id -ErrorAction Stop
                throw 'Read-only filesystem query exceeded five seconds'
            }
            $lines = ($process.StandardOutput.ReadToEnd() + $process.StandardError.ReadToEnd()) -split '\r?\n'
            $query.exit_code = $process.ExitCode
            $query.versions = @($lines | Where-Object { $_ -match '(?i)\b(?:NTFS|LFS)\s+Version\b' })
            if ($process.ExitCode -eq 0 -and $query.versions.Count -gt 0) { $query.status = 'captured' }
            else {
                $query.error = (@($lines | Where-Object { $_ -match '(?i)error|denied|cannot|failed' }) -join '; ')
                if (-not $query.error) { $query.error = 'Filesystem format version not captured; exit=' + $process.ExitCode }
            }
        } catch { $query.error = $_.Exception.Message }
        finally { $process.Dispose() }
        $result.filesystem_version_query = $query
    }
    return $result
}
"""

POWERSHELL_REPLACEMENTS = POWERSHELL_ACL_HELPERS + r"""
$path = Join-Path $EvidenceRoot 'journal with spaces.json'
$diagnostics = @{ evidence_class = 'local_helper'; snapshots = @(); capture_errors = @(); runtime = $null }
try {
    $diagnostics.runtime = Get-UacpRuntimeSnapshot -Path $path
    Write-UacpJson -Path $path -Value @{ generation = 0; values = @(1, 2); text = 'first creation' }
    $diagnostics.snapshots += (Get-UacpAclSnapshot -Path $path -Generation 0)
    $first = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if ($first.generation -ne 0 -or $first.values.Count -ne 2) { throw 'First JSON creation failed' }
    foreach ($generation in 1..3) {
        Write-UacpJson -Path $path -Value @{ generation = $generation; values = @(3, 4); text = 'replacement' }
        $diagnostics.snapshots += (Get-UacpAclSnapshot -Path $path -Generation $generation)
        $json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        if ($json.generation -ne $generation -or $json.values.Count -ne 2) { throw 'JSON replacement failed' }
    }
} catch {
    $diagnostics.capture_errors += @{ message = $_.Exception.Message; stack = $_.ScriptStackTrace }
    throw
} finally {
    Write-Output ('UACP_ACL_DIAGNOSTICS=' + ($diagnostics | ConvertTo-Json -Depth 12 -Compress))
}
foreach ($snapshot in @($diagnostics.snapshots | Select-Object -Skip 1)) {
    $before = New-Object System.Security.AccessControl.RawSecurityDescriptor($diagnostics.snapshots[0].raw_sddl)
    $after = New-Object System.Security.AccessControl.RawSecurityDescriptor($snapshot.raw_sddl)
    # Synthetic comparison fault, when requested by a regression; captured descriptors remain actual.
    # ReplaceFile can mark identical inherited rules auto-inherited; retain all other descriptor checks.
    foreach ($acl in @($before, $after)) {
        $acl.SetFlags($acl.ControlFlags -band (-bnot [System.Security.AccessControl.ControlFlags]::DiscretionaryAclAutoInherited))
    }
    if ($before.GetSddlForm('All') -ne $after.GetSddlForm('All')) {
        throw ('Replacement changed existing permissions at generation ' + $snapshot.generation)
    }
}
if (@(Get-ChildItem -LiteralPath $EvidenceRoot -Filter '*.tmp').Count) { throw 'Successful write left temporary files' }
"""

POWERSHELL_LIFECYCLE_HELPERS = POWERSHELL_ACL_HELPERS + r"""
function Get-UacpLifecycleSnapshot {
    <#.SYNOPSIS Adds the existing comparison normalization to raw diagnostic evidence. #>
    [CmdletBinding()]
    [OutputType([hashtable])]
    param([string]$Path)
    $snapshot = Get-UacpAclSnapshot -Path $Path -Generation $Script:LifecycleGeneration
    $descriptor = New-Object System.Security.AccessControl.RawSecurityDescriptor($snapshot.raw_sddl)
    $descriptor.SetFlags($descriptor.ControlFlags -band
        (-bnot [System.Security.AccessControl.ControlFlags]::DiscretionaryAclAutoInherited))
    $snapshot.normalized_sddl = $descriptor.GetSddlForm('All')
    $descriptor.Owner = [System.Security.Principal.SecurityIdentifier]'S-1-5-32-544'
    $snapshot.expected_writer_sddl = $descriptor.GetSddlForm('All')
    return $snapshot
}

function Save-UacpAclPhase {
    <#.SYNOPSIS Observes only the current task-owned case; never modifies descriptors. #>
    [CmdletBinding()]
    param([string]$Phase, [string]$Temporary, [object]$Session)
    $record = @{ phase = $Phase; generation = $Script:LifecycleGeneration;
        parent = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent;
        destination = $null; temporary = $null; session = $null }
    if (Test-Path -LiteralPath $Script:LifecyclePath -PathType Leaf) {
        $record.destination = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath
    }
    if ($Temporary -and (Test-Path -LiteralPath $Temporary -PathType Leaf)) {
        $record.temporary = Get-UacpLifecycleSnapshot -Path $Temporary
    }
    if ($Session) {
        $record.session = @{ state = $Session.State; phase = $Session.Phase;
            expected_sddl = $Session.ExpectedSddl; staged_sddl = $Session.StagedSddl;
            published_sddl = $Session.PublishedSddl; temporary = $Session.Temporary }
        if ($Session.Temporary -and (Test-Path -LiteralPath $Session.Temporary -PathType Leaf)) {
            $record.temporary = Get-UacpLifecycleSnapshot -Path $Session.Temporary
            $record.temporary_length = (Get-Item -LiteralPath $Session.Temporary -ErrorAction Stop).Length
        }
    }
    $Script:LifecycleCase.phases += $record
}

function Get-UacpLifecycleDacl {
    <#.SYNOPSIS Loads only the DACL for intentional fixture setup; owner, group and SACL are untouched. #>
    [CmdletBinding()]
    [OutputType([System.Security.AccessControl.FileSystemSecurity])]
    param([string]$Path)
    $source = Get-Acl -LiteralPath $Path -ErrorAction Stop
    $access = New-Object -TypeName $source.GetType().FullName
    $section = [System.Security.AccessControl.AccessControlSections]::Access
    $access.SetSecurityDescriptorSddlForm($source.GetSecurityDescriptorSddlForm($section), $section)
    return $access
}

function Set-UacpLifecycleDacl {
    <#.SYNOPSIS Applies only intentional fixture DACL changes; never requests owner or SACL writes. #>
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Path, [System.Security.AccessControl.FileSystemSecurity]$Acl)
    if ($PSCmdlet.ShouldProcess($Path, 'Set task-owned fixture DACL')) {
        if ($Acl -is [System.Security.AccessControl.DirectorySecurity]) {
            $item = New-Object System.IO.DirectoryInfo($Path)
        } else { $item = New-Object System.IO.FileInfo($Path) }
        if ($PSVersionTable.PSEdition -eq 'Desktop') { $item.SetAccessControl($Acl) }
        else { [System.IO.FileSystemAclExtensions]::SetAccessControl($item, $Acl) }
    }
}

function Get-UacpTracedWriter {
    <#.SYNOPSIS Verifies a test-only traced copy against original operations and executable tokens. #>
    [CmdletBinding()]
    [OutputType([string])]
    param()
    $definition = @($ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -eq 'Write-UacpJson'
    }, $true))[0]
    $original = $definition.Extent.Text
    $publicationCalls = @($definition.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and
            $node.Member.Value -in @('Prepare', 'Seal', 'Publish', 'Verify')
    }, $true) | Sort-Object -Property { $_.Extent.StartOffset })
    if ($publicationCalls.Count -ne 4) { throw 'Unexpected writer publication sequence' }
    $insertions = @()
    foreach ($call in $publicationCalls) {
        $phase = $call.Member.Value.ToLowerInvariant()
        $insertions += [pscustomobject]@{
            offset = $call.Extent.StartOffset
            text = "Save-UacpAclPhase -Phase before_$phase -Session `$session; "
        }
        $insertions += [pscustomobject]@{
            offset = $call.Extent.EndOffset
            text = "; Save-UacpAclPhase -Phase after_$phase -Session `$session"
        }
    }
    $traced = $original
    foreach ($insertion in @($insertions | Sort-Object -Property offset -Descending)) {
        $traced = $traced.Insert($insertion.offset - $definition.Extent.StartOffset, $insertion.text)
    }
    if ($env:UACP_TEST_TRACE_FAULT -eq 'argument') {
        $traced = $traced.Replace('$session.Prepare($requiredOwner)', '$session.Prepare($null)')
    } elseif ($env:UACP_TEST_TRACE_FAULT -eq 'sequence') {
        $traced = $traced.Replace('$session.Publish()', '$session.Verify(); $session.Publish()')
    }
    $originalTokens = $null; $originalErrors = $null
    $originalAst = [System.Management.Automation.Language.Parser]::ParseInput(
        $original, [ref]$originalTokens, [ref]$originalErrors)
    $tracedTokens = $null; $tracedErrors = $null
    $tracedAst = [System.Management.Automation.Language.Parser]::ParseInput(
        $traced, [ref]$tracedTokens, [ref]$tracedErrors)
    if ($originalErrors.Count -or $tracedErrors.Count) {
        throw ('Writer instrumentation parse failure: ' + (@($originalErrors) + @($tracedErrors) |
            ForEach-Object { $_.Message + ' at ' + $_.Extent.Text }) -join '; ')
    }
    $traceCommands = @($tracedAst.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.CommandAst] -and
            $node.GetCommandName() -eq 'Save-UacpAclPhase'
    }, $true))
    if ($traceCommands.Count -ne 8) { throw 'Expected exactly eight observation statements' }
    $originalSequence = @($originalAst.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.CommandAst] -or
            $node -is [System.Management.Automation.Language.InvokeMemberExpressionAst]
    }, $true) | ForEach-Object { $_.Extent.Text })
    $tracedSequence = @($tracedAst.FindAll({
        param($node)
        ($node -is [System.Management.Automation.Language.CommandAst] -and
            $node.GetCommandName() -ne 'Save-UacpAclPhase') -or
            $node -is [System.Management.Automation.Language.InvokeMemberExpressionAst]
    }, $true) | ForEach-Object { $_.Extent.Text })
    $originalExecutable = @($originalTokens | Where-Object {
        $_.Kind.ToString() -notin @('NewLine', 'Semi', 'Comment', 'EndOfInput')
    } | ForEach-Object { $_.Kind.ToString() + ':' + $_.Text })
    $tracedExecutable = @(
        foreach ($token in $tracedTokens) {
            $observation = @($traceCommands | Where-Object {
                $token.Extent.StartOffset -ge $_.Extent.StartOffset -and
                    $token.Extent.EndOffset -le $_.Extent.EndOffset
            }).Count -gt 0
            if (-not $observation -and $token.Kind.ToString() -notin @('NewLine', 'Semi', 'Comment', 'EndOfInput')) {
                $token.Kind.ToString() + ':' + $token.Text
            }
        }
    )
    if (($originalSequence -join "`n") -cne ($tracedSequence -join "`n") -or
        ($originalExecutable -join "`n") -cne ($tracedExecutable -join "`n")) {
        throw 'Instrumentation changed writer operations, arguments or executable token sequence'
    }
    $hash = [System.Security.Cryptography.SHA256]::Create()
    try {
        $diagnostics.instrumentation = @{ operation_sequence_verified = $true; executable_tokens_verified = $true;
            original_operations = $originalSequence; observation_count = $traceCommands.Count;
            original_sha256 = [BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($original))).Replace('-', '').ToLowerInvariant();
            traced_sha256 = [BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($traced))).Replace('-', '').ToLowerInvariant() }
    } finally { $hash.Dispose() }
    return $traced
}
"""

POWERSHELL_ACL_LIFECYCLE = POWERSHELL_LIFECYCLE_HELPERS + r"""
$diagnostics = @{ evidence_class = 'filesystem_acl_investigation'; layout = $env:UACP_TEST_ACL_LAYOUT;
    synthetic_sid = $env:UACP_TEST_ACL_SID; claim = 'ACE persistence only; no synthetic SID token or effective-access test';
    cases = @(); failures = @(); comparison_failures = @(); instrumentation = @{}; runtime = $null }
$Script:LifecycleGeneration = 0
try {
    $tracedWriter = Get-UacpTracedWriter
    $diagnostics.runtime = Get-UacpRuntimeSnapshot -Path $EvidenceRoot
    $sid = New-Object System.Security.Principal.SecurityIdentifier($env:UACP_TEST_ACL_SID)
    foreach ($mode in @('direct_replace', 'writer_uninstrumented', 'writer_instrumented')) {
        $Script:LifecycleParent = Join-Path $EvidenceRoot $mode
        $Script:LifecyclePath = Join-Path $Script:LifecycleParent 'synthetic journal with spaces.json'
        $Script:LifecycleCase = @{ mode = $mode; phases = @(); generations = @(); errors = @();
            blocked_generations = @(); owned = $false;
            cleanup = @{ attempted = $false; removed = $false; error = $null }; persistence = $null }
        $diagnostics.cases += $Script:LifecycleCase
        $Script:LifecycleGeneration = 0
        try {
            if (Test-Path -LiteralPath $Script:LifecycleParent) { throw 'Refusing a pre-existing case directory' }
            [System.IO.Directory]::CreateDirectory($Script:LifecycleParent) | Out-Null
            $Script:LifecycleCase.owned = $true
            $Script:LifecycleCase.parent_before_setup = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent
            $Script:LifecycleCase.parent_after_protection = $null
            $parentAcl = Get-UacpLifecycleDacl -Path $Script:LifecycleParent
            if ($diagnostics.layout -ne 'inherited') {
                $parentAcl.SetAccessRuleProtection($true, $true)
                Set-UacpLifecycleDacl -Path $Script:LifecycleParent -Acl $parentAcl -ErrorAction Stop
                $Script:LifecycleCase.parent_after_protection = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent
            }
            $Script:LifecycleCase.parent_before_grant = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent
            if ($diagnostics.layout -eq 'protected_file') {
                [System.IO.File]::WriteAllText($Script:LifecyclePath, '{"generation":0}')
                $fileAcl = Get-UacpLifecycleDacl -Path $Script:LifecyclePath
                $fileAcl.SetAccessRuleProtection($true, $true)
                Set-UacpLifecycleDacl -Path $Script:LifecyclePath -Acl $fileAcl -ErrorAction Stop
            }
            $parentAcl = Get-UacpLifecycleDacl -Path $Script:LifecycleParent
            $grant = New-Object System.Security.AccessControl.FileSystemAccessRule(
                $sid, [System.Security.AccessControl.FileSystemRights]::ReadAndExecute,
                [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
                [System.Security.AccessControl.PropagationFlags]::None,
                [System.Security.AccessControl.AccessControlType]::Allow)
            $parentAcl.AddAccessRule($grant)
            Set-UacpLifecycleDacl -Path $Script:LifecycleParent -Acl $parentAcl -ErrorAction Stop
            $Script:LifecycleCase.parent_with_grant = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent
            if ($diagnostics.layout -ne 'protected_file') {
                [System.IO.File]::WriteAllText($Script:LifecyclePath, '{"generation":0}')
            }
            $Script:LifecycleCase.initial = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath
            $Script:InstallRoot = $Script:LifecycleParent
            foreach ($generation in 1..3) {
                $Script:LifecycleGeneration = $generation
                $before = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath
                $operationError = $null
                try {
                    if ($mode -eq 'direct_replace') {
                        $temporary = $Script:LifecyclePath + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
                        try {
                            [System.IO.File]::WriteAllText($temporary, ('{"generation":' + $generation + '}'))
                            Save-UacpAclPhase -Phase before_replace -Temporary $temporary
                            [System.IO.File]::Replace($temporary, $Script:LifecyclePath, [NullString]::Value)
                            Save-UacpAclPhase -Phase after_replace
                        } finally {
                            try {
                                if (Test-Path -LiteralPath $temporary) { [System.IO.File]::Delete($temporary) }
                            } catch {
                                $Script:LifecycleCase.errors += @{ generation = $generation;
                                    phase = 'temporary_cleanup'; message = $_.Exception.Message;
                                    stack = $_.ScriptStackTrace }
                            }
                        }
                    } elseif ($mode -eq 'writer_uninstrumented') {
                        Write-UacpJson -Path $Script:LifecyclePath -Value @{ generation = $generation }
                    } else {
                        & ([scriptblock]::Create($tracedWriter + "`nWrite-UacpJson -Path `$Script:LifecyclePath -Value @{ generation = $generation }"))
                    }
                } catch {
                    $operationError = $_.Exception.Message
                    $Script:LifecycleCase.errors += @{ generation = $generation; phase = 'operation';
                        message = $operationError; stack = $_.ScriptStackTrace }
                }
                $after = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath
                $Script:LifecycleCase.generations += @{ generation = $generation; before = $before; after = $after;
                    operation_error = $operationError;
                    json_generation = (Get-Content -LiteralPath $Script:LifecyclePath -Raw | ConvertFrom-Json).generation }
                if ($operationError) {
                    if ($generation -lt 3) { $Script:LifecycleCase.blocked_generations = @(($generation + 1)..3) }
                    break
                }
            }
            $parentAcl = Get-UacpLifecycleDacl -Path $Script:LifecycleParent
            $parentAcl.RemoveAccessRuleSpecific($grant)
            Set-UacpLifecycleDacl -Path $Script:LifecycleParent -Acl $parentAcl -ErrorAction Stop
            $parentAfter = Get-UacpLifecycleSnapshot -Path $Script:LifecycleParent
            $childAfter = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath
            $remaining = @($childAfter.dacl_entries | Where-Object { $_.sid -eq $sid.Value })
            $Script:LifecycleCase.persistence = @{ parent_after_removal = $parentAfter;
                child_after_removal = $childAfter;
                explicit = @($remaining | Where-Object { -not $_.inherited });
                inherited = @($remaining | Where-Object { $_.inherited }) }
        } catch {
            $Script:LifecycleCase.errors += @{ generation = $Script:LifecycleGeneration; phase = 'capture_or_setup';
                message = $_.Exception.Message; stack = $_.ScriptStackTrace }
        } finally {
            $Script:LifecycleCase.cleanup.attempted = $Script:LifecycleCase.owned
            try {
                if ($Script:LifecycleCase.owned -and (Test-Path -LiteralPath $Script:LifecycleParent)) {
                    if ($env:UACP_TEST_CLEANUP_FAULT -eq $mode) { throw 'Injected owned-directory cleanup failure' }
                    [System.IO.Directory]::Delete($Script:LifecycleParent, $true)
                }
                $Script:LifecycleCase.cleanup.removed = -not (Test-Path -LiteralPath $Script:LifecycleParent)
            } catch {
                $Script:LifecycleCase.cleanup.error = $_.Exception.Message
                $Script:LifecycleCase.errors += @{ phase = 'cleanup'; message = $_.Exception.Message }
            }
        }
    }
} catch {
    $diagnostics.failures += @{ phase = 'instrumentation_or_runtime'; message = $_.Exception.Message;
        stack = $_.ScriptStackTrace }
} finally {
    foreach ($case in $diagnostics.cases) {
        $beforePhaseName = if ($case.mode -eq 'direct_replace') { 'before_replace' } else { 'before_publish' }
        $afterPhaseName = if ($case.mode -eq 'direct_replace') { 'after_replace' } else { 'after_publish' }
        foreach ($phase in @($case.phases | Where-Object { $_.phase -eq $beforePhaseName })) {
            $after = @($case.phases | Where-Object {
                $_.phase -eq $afterPhaseName -and $_.generation -eq $phase.generation
            })
            $expected = if ($case.mode -eq 'direct_replace') {
                $phase.destination.normalized_sddl
            } else {
                $phase.temporary.expected_writer_sddl
            }
            if ($after.Count -ne 1 -or $null -eq $after[0].destination -or
                $expected -cne $after[0].destination.normalized_sddl) {
                $diagnostics.comparison_failures += @{ mode = $case.mode; generation = $phase.generation;
                    phase = 'publication'; message = 'Expected staged security was not published' }
            }
        }
        if ($null -ne $case.persistence -and
            ($case.persistence.explicit.Count -or $case.persistence.inherited.Count)) {
            $diagnostics.comparison_failures += @{ mode = $case.mode; phase = 'parent_grant_removal';
                message = 'Synthetic child ACE persisted after parent-grant removal' }
        }
    }
    Write-Output ('UACP_ACL_LIFECYCLE=' + ($diagnostics | ConvertTo-Json -Depth 20 -Compress))
}
if ($diagnostics.failures.Count -or $diagnostics.comparison_failures.Count -or
    @($diagnostics.cases | Where-Object { $_.errors.Count }).Count) {
    throw 'ACL investigation has explicit operation, capture or cleanup failures'
}
"""

POWERSHELL_ACL_UNTOUCHED = POWERSHELL_LIFECYCLE_HELPERS + r"""
$diagnostics = @{ evidence_class = 'untouched_parent_control'; mode = $env:UACP_TEST_UNTOUCHED_MODE;
    runtime = $null; instrumentation = @{}; snapshots = @(); phases = @(); errors = @();
    cleanup = @{ attempted = $false; removed = $false; error = $null };
    setup = 'Original directory/filename/payload; no parent ACL, synthetic grant or owner setup' }
$Script:LifecycleGeneration = 0
$Script:LifecycleParent = $EvidenceRoot
$Script:LifecyclePath = Join-Path $EvidenceRoot 'journal with spaces.json'
$Script:LifecycleCase = $diagnostics
try {
    $diagnostics.before_creation = @{ parent = Get-UacpLifecycleSnapshot -Path $EvidenceRoot;
        destination_absent = -not (Test-Path -LiteralPath $Script:LifecyclePath) }
    if (-not $diagnostics.before_creation.destination_absent) { throw 'Refusing an existing destination' }
    $diagnostics.runtime = Get-UacpRuntimeSnapshot -Path $EvidenceRoot
    if ($diagnostics.mode -eq 'writer_instrumented') { $tracedWriter = Get-UacpTracedWriter }
    elseif ($diagnostics.mode -ne 'direct_replace') { throw 'Unknown untouched control mode' }
    Write-UacpJson -Path $Script:LifecyclePath -Value @{ generation = 0; values = @(1, 2); text = 'first creation' }
    $diagnostics.snapshots += @{ generation = 0; parent = Get-UacpLifecycleSnapshot -Path $EvidenceRoot;
        destination = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath }
    foreach ($generation in 1..3) {
        $Script:LifecycleGeneration = $generation
        $value = @{ generation = $generation; values = @(3, 4); text = 'replacement' }
        if ($diagnostics.mode -eq 'direct_replace') {
            $temporary = $Script:LifecyclePath + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
            try {
                [System.IO.File]::WriteAllText($temporary, ($value | ConvertTo-Json -Depth 30),
                    (New-Object System.Text.UTF8Encoding($false)))
                Save-UacpAclPhase -Phase before_replace -Temporary $temporary
                [System.IO.File]::Replace($temporary, $Script:LifecyclePath, [NullString]::Value)
                Save-UacpAclPhase -Phase after_replace
            } finally {
                try { if (Test-Path -LiteralPath $temporary) { [System.IO.File]::Delete($temporary) } }
                catch { $diagnostics.errors += @{ phase = 'temporary_cleanup'; message = $_.Exception.Message } }
            }
        } else {
            & ([scriptblock]::Create($tracedWriter +
                "`nWrite-UacpJson -Path `$Script:LifecyclePath -Value `$value"))
        }
        $diagnostics.snapshots += @{ generation = $generation;
            parent = Get-UacpLifecycleSnapshot -Path $EvidenceRoot;
            destination = Get-UacpLifecycleSnapshot -Path $Script:LifecyclePath;
            json_generation = (Get-Content -LiteralPath $Script:LifecyclePath -Raw | ConvertFrom-Json).generation }
    }
} catch {
    $diagnostics.errors += @{ phase = 'operation_or_capture'; generation = $Script:LifecycleGeneration;
        message = $_.Exception.Message; stack = $_.ScriptStackTrace }
} finally {
    $diagnostics.cleanup.attempted = $true
    try {
        [System.IO.Directory]::Delete($EvidenceRoot, $true)
        $diagnostics.cleanup.removed = -not (Test-Path -LiteralPath $EvidenceRoot)
    } catch {
        $diagnostics.cleanup.error = $_.Exception.Message
        $diagnostics.errors += @{ phase = 'cleanup'; message = $_.Exception.Message }
    }
    Write-Output ('UACP_ACL_UNTOUCHED=' + ($diagnostics | ConvertTo-Json -Depth 20 -Compress))
}
if ($diagnostics.errors.Count) { throw 'Untouched control has operation, capture or cleanup failures' }
if ($diagnostics.mode -ne 'direct_replace') {
    foreach ($snapshot in @($diagnostics.snapshots | Select-Object -Skip 1)) {
        if ($diagnostics.snapshots[0].destination.normalized_sddl -cne $snapshot.destination.normalized_sddl) {
            throw ('Replacement changed existing permissions at generation ' + $snapshot.generation)
        }
    }
}
"""

RENAME_SCENARIOS = (
    "untouched", "inherited", "protected_parent", "protected_file", "creation",
    "locked", "conflict", "stale", "reparse", "links", "unsupported", "permission", "verification", "observation",
    "required_owner", "staging_failure",
)

POWERSHELL_NATIVE_PROOF = POWERSHELL_LIFECYCLE_HELPERS + r"""
$record = @{ evidence_class = 'isolated_native_publication_checkpoint'; mode = $env:UACP_TEST_RENAME_SCENARIO;
    runtime = $null; before = $null; snapshots = @(); errors = @(); expected_failure = $null; native_source_sha256 = $null;
    synthetic_sid = $null; parent_before_grant_removal = $null; child_before_grant_removal = $null;
    parent_after_removal = $null; child_after_removal = $null; initial_owner_sid = $null;
    published_owner_sid = $null; owner_transition_observed = $false;
    api = 'SetFileInformationByHandle'; information_class = 3; extended_flags = 0;
    root_directory = 'NULL; absolute destination; independently pinned parents';
    handles = @(); checks_complete = $false }
$session = $null; $other = $null; $locked = $null; $originalDacl = $null; $originalFileDacl = $null
$case = Join-Path $EvidenceRoot 'native case'
$path = Join-Path $case 'journal with spaces.json'
$sid = [System.Security.Principal.SecurityIdentifier]$env:UACP_TEST_ACL_SID
try {
    $assignments = @($ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.AssignmentStatementAst] -and
            $node.Left.Extent.Text -ceq '$Script:NativeCode'
    }, $true))
    if ($assignments.Count -ne 1) { throw 'Expected one actual native source assignment' }
    $literal = @($assignments[0].Right.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.StringConstantExpressionAst] -and
            $node.StringConstantType -eq 'SingleQuotedHereString'
    }, $true))
    if ($literal.Count -ne 1) { throw 'Expected one literal native implementation' }
    $hash = [System.Security.Cryptography.SHA256]::Create()
    try {
        $record.native_source_sha256 = [BitConverter]::ToString(
            $hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($literal[0].Value))).Replace('-', '').ToLowerInvariant()
    } finally { $hash.Dispose() }
    $record.options = @{ rename_class = [UacpJsonPublication]::RenameClass; stage_creation = 1; guard_creation = 1;
        stage_access = [UacpJsonPublication]::StageAccess; stage_share = [UacpJsonPublication]::StageShare;
        stage_flags = [UacpJsonPublication]::StageFlags; guard_access = [UacpJsonPublication]::GuardAccess;
        guard_share = [UacpJsonPublication]::GuardShare; guard_flags = [UacpJsonPublication]::GuardFlags;
        directory_access = [UacpJsonPublication]::DirectoryAccess; directory_share = [UacpJsonPublication]::DirectoryShare;
        directory_flags = [UacpJsonPublication]::DirectoryFlags; security_information = 7; sacl_requested = $false }
    $record.structure = @{ pointer_bytes = [IntPtr]::Size; root_offset = [UacpJsonPublication]::RootOffset;
        length_offset = [UacpJsonPublication]::LengthOffset; name_offset = [UacpJsonPublication]::NameOffset;
        header_size = [UacpJsonPublication]::HeaderSize; union_bytes = 4; filename_encoding = 'UTF-16LE';
        filename_length_includes_terminator = $false }
    if (Test-Path -LiteralPath $case) { throw 'Refusing existing checkpoint directory' }
    [System.IO.Directory]::CreateDirectory($case) | Out-Null
    $record.runtime = Get-UacpRuntimeSnapshot -Path $case
    $Script:LifecycleGeneration = 0
    $record.parent_untouched = Get-UacpLifecycleSnapshot -Path $case
    if ($record.mode -in @('inherited', 'protected_parent', 'protected_file')) {
        $record.synthetic_sid = $sid.Value
        $acl = Get-UacpLifecycleDacl -Path $case
        if ($record.mode -ne 'inherited') {
            $acl.SetAccessRuleProtection($true, $true)
            Set-UacpLifecycleDacl -Path $case -Acl $acl
        }
        if ($record.mode -eq 'protected_file') {
            [IO.File]::WriteAllText($path, '{"generation":0}')
            $acl = Get-UacpLifecycleDacl -Path $path
            $acl.SetAccessRuleProtection($true, $true)
            Set-UacpLifecycleDacl -Path $path -Acl $acl
        }
        $acl = Get-UacpLifecycleDacl -Path $case
        $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($sid,
            [System.Security.AccessControl.FileSystemRights]::ReadAndExecute,
            [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
            [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule); Set-UacpLifecycleDacl -Path $case -Acl $acl
    }
    if ($record.mode -ne 'creation') {
        if ($record.mode -ne 'protected_file') { Write-UacpJson -Path $path -Value @{ generation = 0 } }
        $record.before = Get-UacpLifecycleSnapshot -Path $path
    }
    if ($record.mode -eq 'links') {
        New-Item -ItemType HardLink -Path (Join-Path $case 'other link.json') -Target $path -ErrorAction Stop | Out-Null
    }
    if ($record.mode -eq 'reparse') {
        $target = Join-Path $case 'real directory'
        [IO.Directory]::CreateDirectory($target) | Out-Null
        New-Item -ItemType Junction -Path (Join-Path $case 'junction') -Target $target -ErrorAction Stop | Out-Null
        $path = Join-Path $case 'junction\journal.json'
    }
    if ($record.mode -eq 'unsupported') { $path += ':alternate.json' }
    $session = New-Object UacpJsonPublication($case, $path)
    $record.replace_if_exists = $record.mode -ne 'creation'
    if ($record.mode -eq 'stale') { [IO.File]::WriteAllText($session.GuardPath, 'unidentified guard: preserve') }
    if ($record.mode -eq 'permission') {
        $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
        try { $user = $identity.User } finally { $identity.Dispose() }
        $originalDacl = Get-UacpLifecycleDacl -Path $case
        $acl = Get-UacpLifecycleDacl -Path $case
        $deny = New-Object System.Security.AccessControl.FileSystemAccessRule($user,
            [System.Security.AccessControl.FileSystemRights]::CreateFiles,
            [System.Security.AccessControl.AccessControlType]::Deny)
        $acl.AddAccessRule($deny); Set-UacpLifecycleDacl -Path $case -Acl $acl
    }
    try {
        $requiredOwner = if ($record.mode -eq 'required_owner') { 'S-1-5-32-544' }
                         elseif ($record.mode -eq 'staging_failure') { 'S-1-0-0' }
                         else { $null }
        $record.initial_owner_sid = if ($record.before) { $record.before.owner_sid } else { $null }
        $session.Prepare($requiredOwner)
        $record.staged_before_content = Get-UacpLifecycleSnapshot -Path $session.Temporary
        $record.staged_native_sddl = $session.StagedSddl
        $record.expected_native_sddl = $session.ExpectedSddl
        $record.expected_owner_sid = (New-Object System.Security.AccessControl.RawSecurityDescriptor($session.ExpectedSddl)).Owner.Value
        $record.staged_length_before_content = (Get-Item -LiteralPath $session.Temporary -ErrorAction Stop).Length
        if ($record.staged_length_before_content -ne 0 -or
            $record.staged_native_sddl -cne $record.expected_native_sddl) { throw 'Staging proof failed' }
        if ($record.before -and $record.staged_before_content.normalized_sddl -cne $record.before.normalized_sddl) {
            throw 'Independent managed staging comparison failed'
        }
        $session.Seal('{"generation":1}')
        if ($record.mode -eq 'conflict') {
            $other = New-Object UacpJsonPublication($case, $path)
            try { $other.Prepare($null); throw 'Conflicting publisher unexpectedly acquired guard' }
            catch {
                if ($other.NativeError -notin @(80, 183) -or $other.GuardOwned) { throw }
                $record.expected_failure = @{ phase = $other.Phase; message = $_.Exception.Message; code = $other.NativeError }
            } finally { $other.Dispose() }
            if (-not (Test-Path -LiteralPath $session.Temporary) -or
                -not (Test-Path -LiteralPath $session.GuardPath)) { throw 'Conflicting publisher disturbed owned files' }
        }
        if ($record.mode -eq 'locked') {
            $locked = [IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
        }
        $session.Publish()
        if ($record.mode -eq 'verification') {
            # Test-only interference between the actual publish and verify calls.
            $acl = Get-UacpLifecycleDacl -Path $path
            $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($sid,
                [System.Security.AccessControl.FileSystemRights]::ReadAndExecute,
                [System.Security.AccessControl.AccessControlType]::Allow)
            $acl.AddAccessRule($rule); Set-UacpLifecycleDacl -Path $path -Acl $acl
        }
        if ($record.mode -eq 'observation') {
            [IO.File]::Move($path, (Join-Path $case 'moved-published.json'))
            $session.ObservePublication()
        }
        $session.Verify()
        if ($record.mode -in @('locked', 'permission', 'verification', 'observation', 'stale', 'links', 'reparse', 'unsupported')) {
            throw 'Expected failure did not occur'
        }
    } catch {
        if ($record.mode -eq 'staging_failure' -and $session.Phase -eq 'stage') {
            $record.staged_length_at_failure = if (Test-Path -LiteralPath $session.Temporary -PathType Leaf) {
                (Get-Item -LiteralPath $session.Temporary -ErrorAction Stop).Length
            } else { $null }
            $record.payload_written_before_security = $false
        } elseif ($record.mode -notin @('locked', 'permission', 'verification', 'observation', 'stale', 'links',
                'reparse', 'unsupported')) { throw }
        $record.expected_failure = @{ phase = $session.Phase; message = $_.Exception.Message; code = $session.NativeError }
        if ($_.Exception.Message -match 'Expected failure did not occur|Staging proof failed') { throw }
    } finally {
        if ($locked) { $locked.Dispose(); $locked = $null }
        if ($originalFileDacl) { Set-UacpLifecycleDacl -Path $path -Acl $originalFileDacl }
        if ($originalDacl) { Set-UacpLifecycleDacl -Path $case -Acl $originalDacl }
    }
    $record.result = @{ state = $session.State; phase = $session.Phase; api_succeeded = $session.ApiSucceeded;
        attempted = $session.PublicationAttempted; observation_error = $session.ObservationError;
        stage_identity = $session.StageIdentity; expected_sddl = $session.ExpectedSddl }
    $session.Dispose()
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        $record.after = Get-UacpLifecycleSnapshot -Path $path
        $record.published_owner_sid = $record.after.owner_sid
        $record.owner_transition_observed = [bool]($record.initial_owner_sid -and
            $record.initial_owner_sid -cne $record.published_owner_sid)
    }
    if ($record.mode -eq 'stale') {
        $record.conflicting_guard = [IO.File]::ReadAllText($session.GuardPath)
    }
    if ($record.mode -in @('inherited', 'protected_parent', 'protected_file')) {
        $record.parent_before_grant_removal = Get-UacpLifecycleSnapshot -Path $case
        $record.child_before_grant_removal = Get-UacpLifecycleSnapshot -Path $path
        $acl = Get-UacpLifecycleDacl -Path $case
        $acl.PurgeAccessRules($sid); Set-UacpLifecycleDacl -Path $case -Acl $acl
        $record.parent_after_removal = Get-UacpLifecycleSnapshot -Path $case
        $record.child_after_removal = Get-UacpLifecycleSnapshot -Path $path
    }
    $record.checks_complete = $true
} catch { $record.errors += @{ message = $_.Exception.Message; stack = $_.ScriptStackTrace } }
finally {
    foreach ($item in @($other, $session)) {
        if ($item) {
            if ($item -eq $session) {
                $record.result = @{ state = $session.State; phase = $session.Phase; api_succeeded = $session.ApiSucceeded;
                    attempted = $session.PublicationAttempted; observation_error = $session.ObservationError;
                    stage_identity = $session.StageIdentity; expected_sddl = $session.ExpectedSddl;
                    published_sddl = $session.PublishedSddl; native_error = $session.NativeError }
            }
            $item.Dispose()
            $record.handles += @{ opened = $item.HandlesOpened; closed = $item.HandlesClosed;
                disposed = $item.Disposed; guard_owned = $item.GuardOwned;
                guard_remaining = $item.GuardPath -and (Test-Path -LiteralPath $item.GuardPath);
                temporary_remaining = $item.Temporary -and (Test-Path -LiteralPath $item.Temporary);
                cleanup_errors = @($item.CleanupErrors) }
        }
    }
    Write-Output ('UACP_NATIVE_PROOF=' + ($record | ConvertTo-Json -Depth 20 -Compress))
}
if ($record.errors.Count -or -not $record.checks_complete) { throw 'Native checkpoint incomplete or failed' }
"""

WRITER_SCENARIOS = (
    "managed_owner", "staged_security_failure", "published_verification_failure",
    "indeterminate_publication_failure", "finalization_after_writer_failure",
    "early_finalization_initializes_helper", "directory_trust_refusal", "state_acl_reorder",
)

POWERSHELL_WRITER_INTEGRATION = POWERSHELL_LIFECYCLE_HELPERS + r"""
$scenario = $env:UACP_TEST_WRITER_SCENARIO
$record = @{ evidence_class = 'integrated_writer_not_native_acceptance'; scenario = $scenario;
    runtime = Get-UacpRuntimeSnapshot -Path $EvidenceRoot; checks_complete = $false; fixture_phase = 'setup';
    errors = @();
    failure = $null; cleanup_errors = @() }
$Script:LifecycleGeneration = 0
$path = Join-Path $EvidenceRoot 'writer integration.json'
$marker = 'UACP_PRIVATE_PAYLOAD_MUST_NOT_BE_STAGED'
function Restore-UacpTestDirectoryAccess {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$Path)
    if (Test-Path -LiteralPath $Path -PathType Container) {
        $acl = Get-UacpLifecycleDacl -Path $Path
        $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
        try { $sid = $identity.User }
        finally { $identity.Dispose() }
        $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
            $sid, [System.Security.AccessControl.FileSystemRights]::FullControl,
            [System.Security.AccessControl.AccessControlType]::Allow)))
        Set-UacpLifecycleDacl -Path $Path -Acl $acl
    }
}
try {
    $evidenceAcl = Get-UacpLifecycleDacl -Path $EvidenceRoot
    $evidenceAcl.SetAccessRuleProtection($true, $false)
    foreach ($rule in @($evidenceAcl.Access)) { $evidenceAcl.RemoveAccessRuleSpecific($rule) }
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    try { $coordinatorSid = $identity.User }
    finally { $identity.Dispose() }
    foreach ($trustedSid in @($coordinatorSid,
        (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-18')),
        (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')))) {
        $evidenceAcl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
            $trustedSid, [System.Security.AccessControl.FileSystemRights]::FullControl,
            [System.Security.AccessControl.AccessControlType]::Allow)))
    }
    Set-UacpLifecycleDacl -Path $EvidenceRoot -Acl $evidenceAcl
    if ($scenario -eq 'managed_owner') {
        $Script:InstallRoot = Join-Path $EvidenceRoot 'managed install'
        [System.IO.Directory]::CreateDirectory($Script:InstallRoot) | Out-Null
        $path = Join-Path $Script:InstallRoot 'managed journal.json'
        [System.IO.File]::WriteAllText($path, '{"generation":0}', (New-Object System.Text.UTF8Encoding($false)))
        $record.before = Get-UacpLifecycleSnapshot -Path $path
        try { Write-UacpJson -Path $path -Value @{ generation = 1; text = 'managed owner result' } }
        catch {
            $baseException = $_.Exception.GetBaseException()
            $record.failure = @{ message = $_.Exception.Message;
                state = $_.Exception.Data['UacpPublicationState'];
                phase = $_.Exception.Data['UacpPublicationPhase'];
                api_succeeded = $_.Exception.Data['UacpPublicationApiSucceeded'];
                native_error = if ($baseException -is [System.ComponentModel.Win32Exception]) {
                    $baseException.NativeErrorCode
                } else { $null } }
        }
        $record.after = Get-UacpLifecycleSnapshot -Path $path
        $record.required_owner_sid = 'S-1-5-32-544'
        $record.owner_transition_observed = $record.before.owner_sid -cne $record.after.owner_sid
        $record.json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        $record.temporary_files = @(Get-ChildItem -LiteralPath $EvidenceRoot -Filter '*.tmp' -Recurse |
            ForEach-Object { $_.FullName })
        $record.destination = $path
    } elseif ($scenario -eq 'staged_security_failure') {
        $Script:InstallRoot = Join-Path $EvidenceRoot 'managed install'
        [System.IO.Directory]::CreateDirectory($Script:InstallRoot) | Out-Null
        $path = Join-Path $Script:InstallRoot 'protected journal.json'
        [System.IO.File]::WriteAllText($path, '{"generation":0}', (New-Object System.Text.UTF8Encoding($false)))
        $record.before = Get-UacpLifecycleSnapshot -Path $path
        $writer = @($ast.FindAll({
            param($node)
            $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
                $node.Name -eq 'Write-UacpJson'
        }, $true))
        if ($writer.Count -ne 1) { throw 'Expected one actual writer definition' }
        $writerText = $writer[0].Extent.Text
        $prepareCall = '$session.Prepare($requiredOwner)'
        if ($writerText.IndexOf($prepareCall, [System.StringComparison]::Ordinal) -lt 0 -or
            $writerText.IndexOf($prepareCall, [System.StringComparison]::Ordinal) -ne
                $writerText.LastIndexOf($prepareCall, [System.StringComparison]::Ordinal)) {
            throw 'Required-owner call was not unique'
        }
        $writerText = $writerText.Replace($prepareCall, '$session.Prepare(''S-1-0-0'')')
        $stageProbe = '$failure = $_; if ($null -ne $session -and $session.Temporary -and ' +
            '[System.IO.File]::Exists($session.Temporary)) { ' +
            '$Script:StageLengthAtFailure = (Get-Item -LiteralPath $session.Temporary -ErrorAction Stop).Length }'
        if ($writerText.IndexOf('$failure = $_', [System.StringComparison]::Ordinal) -lt 0 -or
            $writerText.IndexOf('$failure = $_', [System.StringComparison]::Ordinal) -ne
                $writerText.LastIndexOf('$failure = $_', [System.StringComparison]::Ordinal)) {
            throw 'Writer failure boundary was not unique'
        }
        $writerText = $writerText.Replace('$failure = $_', $stageProbe)
        . ([scriptblock]::Create($writerText))
        $Script:StageLengthAtFailure = $null
        try { Write-UacpJson -Path $path -Value @{ secret = $marker } }
        catch {
            $baseException = $_.Exception.GetBaseException()
            $record.failure = @{ message = $_.Exception.Message;
                state = $_.Exception.Data['UacpPublicationState'];
                phase = $_.Exception.Data['UacpPublicationPhase'];
                api_succeeded = $_.Exception.Data['UacpPublicationApiSucceeded'];
                native_error = if ($baseException -is [System.ComponentModel.Win32Exception]) {
                    $baseException.NativeErrorCode
                } else { $null } }
        }
        $record.stage_length_at_failure = $Script:StageLengthAtFailure
        $record.after = Get-UacpLifecycleSnapshot -Path $path
        $record.destination_json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        $record.temporary_files = @(Get-ChildItem -LiteralPath $EvidenceRoot -Filter '*.tmp' -Recurse |
            ForEach-Object { $_.FullName })
    } elseif ($scenario -eq 'directory_trust_refusal') {
        $Script:StateRoot = Join-Path $EvidenceRoot 'service-writable state'
        [System.IO.Directory]::CreateDirectory($Script:StateRoot) | Out-Null
        $path = Join-Path $Script:StateRoot 'authority.json'
        [System.IO.File]::WriteAllText($path, '{"generation":0}', (New-Object System.Text.UTF8Encoding($false)))
        $sid = 'S-1-5-80-101-102-103-104-105'
        $acl = Get-UacpLifecycleDacl -Path $Script:StateRoot
        $acl.SetAccessRuleProtection($true, $false)
        $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
        try { $coordinatorSid = $identity.User }
        finally { $identity.Dispose() }
        foreach ($trustedSid in @($coordinatorSid,
            (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-18')),
            (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')))) {
            $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
                $trustedSid, [System.Security.AccessControl.FileSystemRights]::FullControl,
                [System.Security.AccessControl.AccessControlType]::Allow)))
        }
        $grant = New-Object System.Security.AccessControl.FileSystemAccessRule(
            (New-Object System.Security.Principal.SecurityIdentifier($sid)),
            [System.Security.AccessControl.FileSystemRights]0x1201bf,
            [System.Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($grant)
        Set-UacpLifecycleDacl -Path $Script:StateRoot -Acl $acl
        $fileAcl = Get-UacpLifecycleDacl -Path $path
        $fileAcl.SetAccessRuleProtection($true, $false)
        foreach ($rule in @($fileAcl.Access)) { $fileAcl.RemoveAccessRuleSpecific($rule) }
        foreach ($trustedSid in @($coordinatorSid,
            (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-18')),
            (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')))) {
            $fileAcl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
                $trustedSid, [System.Security.AccessControl.FileSystemRights]::FullControl,
                [System.Security.AccessControl.AccessControlType]::Allow)))
        }
        Set-UacpLifecycleDacl -Path $path -Acl $fileAcl
        $record.destination = $path
        $record.checked_directory = $Script:StateRoot
        $record.service_style_sid = $sid
        $record.before = Get-UacpLifecycleSnapshot -Path $path
        $record.root_before = Get-UacpLifecycleSnapshot -Path $Script:StateRoot
        try { Write-UacpJson -Path $path -Value @{ secret = $marker } }
        catch {
            $record.failure = @{ message = $_.Exception.Message;
                state = $_.Exception.Data['UacpPublicationState'];
                phase = $_.Exception.Data['UacpPublicationPhase'];
                api_succeeded = $_.Exception.Data['UacpPublicationApiSucceeded'] }
        }
        $record.after = Get-UacpLifecycleSnapshot -Path $path
        $record.destination_json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        $record.temporary_files = @(Get-ChildItem -LiteralPath $Script:StateRoot -Filter '*.tmp' -Recurse |
            ForEach-Object { $_.FullName })
    } elseif ($scenario -eq 'state_acl_reorder') {
        $Script:StateRoot = Join-Path $EvidenceRoot 'administrative state'
        [System.IO.Directory]::CreateDirectory($Script:StateRoot) | Out-Null
        $authoritySid = 'S-1-5-80-201-202-203-204-205'
        $validatorSid = 'S-1-5-80-301-302-303-304-305'
        $roleSids = [ordered]@{
            consumer = 'S-1-5-80-401-402-403-404-405'
            other = 'S-1-5-80-501-502-503-504-505'
            reviewer = 'S-1-5-80-601-602-603-604-605'
            reviewer_other = 'S-1-5-80-701-702-703-704-705'
            unconfigured = 'S-1-5-80-801-802-803-804-805'
            validator = $validatorSid
            authority = $authoritySid
        }
        $record.role_sids = $roleSids
        $adminOnlySddl = 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
        $record.fixture_phase = 'protecting_administrative_state_root'
        Set-UacpProtection -Path $Script:StateRoot -Sddl $adminOnlySddl
        $record.root_before_publication = Get-UacpLifecycleSnapshot -Path $Script:StateRoot
        $fullControlMask = [int][System.Security.AccessControl.FileSystemRights]::FullControl
        $expectedRootAces = @(
            ('AccessAllowed|S-1-5-18|{0}|3|False' -f $fullControlMask),
            ('AccessAllowed|S-1-5-32-544|{0}|3|False' -f $fullControlMask)
        )
        $actualRootAces = @($record.root_before_publication.dacl_entries | ForEach-Object {
            '{0}|{1}|{2}|{3}|{4}' -f $_.type, $_.sid, $_.access_mask, $_.flags_value, $_.inherited
        } | Sort-Object)
        if ($record.root_before_publication.owner_sid -ne 'S-1-5-32-544' -or
            $record.root_before_publication.group_sid -ne 'S-1-5-32-544' -or
            -not $record.root_before_publication.dacl_protected -or
            ($actualRootAces -join ';') -ne (($expectedRootAces | Sort-Object) -join ';')) {
            throw 'StateRoot is not the exact protected administrative-only descriptor before publication'
        }
        $record.authority_sid = $authoritySid
        $record.validator_sid = $validatorSid
        $record.destination = Join-Path $Script:StateRoot 'authority.json'
        $value = @{ protocol_version = 1; authority_sid = $authoritySid; validator_sid = $validatorSid }
        $record.fixture_phase = 'publishing_configuration'
        Write-UacpJson -Path $record.destination -Value $value
        $readerSids = @($roleSids.consumer, $roleSids.other, $roleSids.reviewer,
            $roleSids.reviewer_other, $roleSids.unconfigured, $roleSids.validator, $roleSids.authority)
        $configSddl = 'O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)'
        foreach ($sid in $readerSids) {
            $configSddl += '(A;;0x1200a9;;;' + $sid + ')'
        }
        $record.fixture_phase = 'protecting_configuration'
        Set-UacpProtection -Path $record.destination -Sddl $configSddl
        $record.config_before_parent_change = Get-UacpLifecycleSnapshot -Path $record.destination
        $record.contents_before_parent_change = [System.IO.File]::ReadAllText($record.destination)
        $stateAclSddl = 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
        $stateAclSddl += '(A;;0x1201bf;;;' + $authoritySid + ')'
        $stateAclSddl += '(A;OICIIO;0x1301bf;;;' + $authoritySid + ')'
        foreach ($role in @('consumer', 'other', 'reviewer', 'reviewer_other', 'unconfigured', 'validator')) {
            $stateAclSddl += '(A;;0x1200a0;;;' + $roleSids[$role] + ')'
        }
        $record.fixture_phase = 'applying_state_acl'
        Set-UacpProtection -Path $Script:StateRoot -Sddl $stateAclSddl
        $record.fixture_phase = 'verifying_configuration_preservation'
        $record.root_after_service_grant = Get-UacpLifecycleSnapshot -Path $Script:StateRoot
        $record.config_after_parent_change = Get-UacpLifecycleSnapshot -Path $record.destination
        $record.contents_after_parent_change = [System.IO.File]::ReadAllText($record.destination)
        $record.config_json = Get-Content -LiteralPath $record.destination -Raw | ConvertFrom-Json
        $record.temporary_files = @(Get-ChildItem -LiteralPath $Script:StateRoot -Filter '*.tmp' -Recurse |
            ForEach-Object { $_.FullName })
        Restore-UacpTestDirectoryAccess -Path $Script:StateRoot
    } elseif ($scenario -in @('published_verification_failure', 'indeterminate_publication_failure')) {
        $writer = @($ast.FindAll({
            param($node)
            $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
                $node.Name -eq 'Write-UacpJson'
        }, $true))
        if ($writer.Count -ne 1) { throw 'Expected one actual writer definition' }
        $writerText = $writer[0].Extent.Text
        $publishCall = '$session.Publish()'
        if ($writerText.IndexOf($publishCall, [System.StringComparison]::Ordinal) -lt 0 -or
            $writerText.IndexOf($publishCall, [System.StringComparison]::Ordinal) -ne
                $writerText.LastIndexOf($publishCall, [System.StringComparison]::Ordinal)) {
            throw 'Publication call was not unique'
        }
        if ($scenario -eq 'published_verification_failure') {
            $interference = '$session.Publish(); $acl = Get-UacpLifecycleDacl -Path $fullPath; ' +
                '$sid = New-Object System.Security.Principal.SecurityIdentifier(''S-1-0-0''); ' +
                '$rule = New-Object System.Security.AccessControl.FileSystemAccessRule($sid, ' +
                '[System.Security.AccessControl.FileSystemRights]::ReadAndExecute, ' +
                '[System.Security.AccessControl.AccessControlType]::Allow); ' +
                '$acl.AddAccessRule($rule); Set-UacpLifecycleDacl -Path $fullPath -Acl $acl'
        } else {
            $interference = '$session.Publish(); [System.IO.File]::Move($fullPath, ' +
                '(Join-Path $EvidenceRoot ''moved-published.json'')); $session.ObservePublication()'
        }
        $writerText = $writerText.Replace($publishCall, $interference)
        . ([scriptblock]::Create($writerText))
        $record.destination = $path
        $record.moved_destination = Join-Path $EvidenceRoot 'moved-published.json'
        try { Write-UacpJson -Path $path -Value @{ generation = 1; text = 'published payload' } }
        catch {
            $record.failure = @{ message = $_.Exception.Message;
                state = $_.Exception.Data['UacpPublicationState'];
                phase = $_.Exception.Data['UacpPublicationPhase'];
                api_succeeded = $_.Exception.Data['UacpPublicationApiSucceeded'] }
        }
        $record.destination_exists = Test-Path -LiteralPath $path -PathType Leaf
        $record.moved_exists = Test-Path -LiteralPath $record.moved_destination -PathType Leaf
        if ($record.destination_exists) {
            $record.destination_json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
            $record.destination_after = Get-UacpLifecycleSnapshot -Path $path
        }
        if ($record.moved_exists) {
            $record.moved_json = Get-Content -LiteralPath $record.moved_destination -Raw | ConvertFrom-Json
        }
        $record.temporary_files = @(Get-ChildItem -LiteralPath $EvidenceRoot -Filter '*.tmp' -Recurse |
            ForEach-Object { $_.FullName })
    } elseif ($scenario -eq 'finalization_after_writer_failure') {
        $path = Join-Path $EvidenceRoot 'creation-journal.json'
        [System.IO.File]::WriteAllText($path, '{"original":true}', (New-Object System.Text.UTF8Encoding($false)))
        $lock = [System.IO.File]::Open($path, [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
        $Script:Rows = @{}
        $Script:Identities = @{}
        $Script:Journal = @{ roots = @(); users = @(); services = @(); errors = @() }
        $Script:ProductionPassed = $true
        $Script:ForcedTermination = $false
        $FixtureResult = 'success'
        $cleanup = @{ services = @(); processes = @(); resources = @(); errors = @();
            service_errors = @(); process_errors = @(); resource_errors = @() }
        try { Save-UacpFinalEvidence -Cleanup $cleanup -EvidenceRoot $EvidenceRoot -ReviewedSha ('1' * 40) }
        finally { $lock.Dispose() }
        $record.journal_text = [System.IO.File]::ReadAllText($path)
        $record.cleanup_exists = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'cleanup.json') -PathType Leaf
        $record.observations_exists = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'observations.json') -PathType Leaf
        $record.journal_errors = @($Script:Journal.errors)
        $record.cleanup_errors = @($cleanup.errors)
        $record.checks_complete = $record.cleanup_exists -and $record.observations_exists -and
            $record.journal_errors.Count -gt 0
        Write-Output ('UACP_WRITER_INTEGRATION=' + ($record | ConvertTo-Json -Depth 20 -Compress))
        $exitGuard = $ast.EndBlock.Statements[-1]
        if ($exitGuard -isnot [System.Management.Automation.Language.IfStatementAst]) {
            throw 'Actual exit guard missing'
        }
        & ([scriptblock]::Create($exitGuard.Extent.Text))
    } elseif ($scenario -eq 'early_finalization_initializes_helper') {
        $record.helper_initialized_before = $null -ne ('UacpJsonPublication' -as [type])
        $Script:Rows = @{}
        $Script:Identities = @{}
        $Script:Journal = @{ roots = @(); users = @(); services = @(); errors = @() }
        $Script:ProductionPassed = $false
        $Script:ForcedTermination = $false
        $FixtureResult = 'blocked'
        $cleanup = @{ services = @(); processes = @(); resources = @(); errors = @();
            service_errors = @(); process_errors = @(); resource_errors = @() }
        Save-UacpFinalEvidence -Cleanup $cleanup -EvidenceRoot $EvidenceRoot -ReviewedSha ('1' * 40)
        $record.helper_initialized_after = $null -ne ('UacpJsonPublication' -as [type])
        $record.cleanup_errors = @($cleanup.errors)
        $record.journal_exists = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'creation-journal.json') -PathType Leaf
        $record.cleanup_exists = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'cleanup.json') -PathType Leaf
        $record.observations_exists = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'observations.json') -PathType Leaf
        $record.checks_complete = $record.journal_exists -and $record.cleanup_exists -and
            $record.observations_exists -and $Script:Journal.errors.Count -eq 0
    } else {
        throw ('Unknown writer integration scenario: ' + $scenario)
    }
    if ($scenario -ne 'finalization_after_writer_failure') {
        $record.fixture_phase = 'complete'
        $record.checks_complete = $true
        Write-Output ('UACP_WRITER_INTEGRATION=' + ($record | ConvertTo-Json -Depth 20 -Compress))
    }
} catch {
    $baseException = $_.Exception.GetBaseException()
    $record.errors += @{ message = $_.Exception.Message; stack = $_.ScriptStackTrace;
        fixture_phase = $record.fixture_phase;
        state = $_.Exception.Data['UacpPublicationState'];
        phase = $_.Exception.Data['UacpPublicationPhase'];
        api_succeeded = $_.Exception.Data['UacpPublicationApiSucceeded'];
        native_error = if ($baseException -is [System.ComponentModel.Win32Exception]) {
            $baseException.NativeErrorCode
        } else { $null } }
    if ($scenario -eq 'state_acl_reorder') {
        try { Restore-UacpTestDirectoryAccess -Path $Script:StateRoot }
        catch { $record.cleanup_errors += $_.Exception.Message }
    }
    if (-not $record.checks_complete) {
        Write-Output ('UACP_WRITER_INTEGRATION=' + ($record | ConvertTo-Json -Depth 20 -Compress))
    }
    throw
}
"""

PRIMARY_DIAGNOSTICS = {
    "test_powershell_actual_json_writer_creates_and_replaces_spaced_paths": "original",
    "test_powershell_acl_lifecycle_captures_controls_and_preserves_permissions": "lifecycle",
    "test_powershell_untouched_parent_preserves_replacement_permissions": "untouched",
    "test_powershell_raw_replace_characterization": "untouched",
    "test_powershell_native_publication_checkpoint": "rename",
    "test_powershell_integrated_writer_contract": "writer",
}
DIAGNOSTIC_MARKERS = {
    "UACP_ACL_DIAGNOSTICS=": "original",
    "UACP_ACL_LIFECYCLE=": "lifecycle",
    "UACP_ACL_UNTOUCHED=": "untouched",
    "UACP_NATIVE_PROOF=": "rename",
    "UACP_WRITER_INTEGRATION=": "writer",
}
_diagnostic_directory: Path | None = None
_retention_errors: list[str] = []


class DiagnosticIdentity(TypedDict):
    test: str
    runtime: str
    kind: str
    layout: str | None
    mode: str | None


def diagnostic_identity(nodeid: str) -> DiagnosticIdentity | None:
    name = nodeid.split("::")[-1].split("[", 1)[0]
    if name not in PRIMARY_DIAGNOSTICS:
        return None
    parameters = nodeid.split("[", 1)[1].rstrip("]").split("-")
    runtime = next(value for value in parameters if value in {"powershell", "pwsh"})
    kind = PRIMARY_DIAGNOSTICS[name]
    layout = next((value for value in parameters if value in {
        "inherited", "protected_parent", "protected_file",
    }), None)
    mode_values = (set(RENAME_SCENARIOS) if kind == "rename" else
                   set(WRITER_SCENARIOS) if kind == "writer" else
                   {"direct_replace", "writer_instrumented"})
    mode = next((value for value in parameters if value in mode_values), None)
    if kind in {"rename", "writer"}:
        layout = None
    elif kind == "untouched":
        mode = "direct_replace" if name == "test_powershell_raw_replace_characterization" else "writer_instrumented"
    return {"test": name, "runtime": runtime, "kind": kind, "layout": layout, "mode": mode}


def full_diagnostic_expectation() -> list[DiagnosticIdentity]:
    result = []
    for runtime in ("powershell", "pwsh"):
        for name, kind in PRIMARY_DIAGNOSTICS.items():
            parameters = [runtime]
            variants = RENAME_SCENARIOS if kind == "rename" else (
                WRITER_SCENARIOS if kind == "writer" else
                ("inherited", "protected_parent", "protected_file") if kind == "lifecycle" else (
                ("",)
            ))
            for variant in variants:
                identity = diagnostic_identity(name + "[" + "-".join(parameters + [variant]) + "]")
                assert identity is not None
                result.append(identity)
    return result


def diagnostic_directory_name() -> str:
    run = os.environ.get("GITHUB_RUN_ID", "local")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run) or not re.fullmatch(r"[0-9]+", attempt):
        raise ValueError("Invalid diagnostic run identity")
    return f"uacp-ordinary-diagnostics-{run}-{attempt}"


def build_diagnostic_manifest(
    expected: list[DiagnosticIdentity], entries: list[dict[str, Any]],
) -> dict[str, Any]:
    issues = []
    for identity in expected:
        matches = [entry for entry in entries if entry["expected_identity"] == identity]
        if len(matches) != 1:
            issues.append({"identity": identity, "error": "missing" if not matches else "duplicate"})
    for entry in entries:
        if entry["validation_errors"]:
            issues.append({"file": entry["record_file"], "errors": entry["validation_errors"]})
        if entry["expected_identity"] is not None and entry["expected_identity"] not in expected:
            issues.append({"file": entry["record_file"], "error": "unexpected primary identity"})
    return {"evidence_class": "ordinary_ci_diagnostics_not_native_acceptance",
            "full_expectation": full_diagnostic_expectation(), "selected_expected": expected,
            "entries": entries, "identity_issues": issues, "identities_complete": not issues,
            "observations_complete": not issues and all(
                entry["observations_complete"] for entry in entries if entry["expected_identity"] is not None
            )}


def finish_diagnostic_retention(directory: Path, *, retain: bool) -> None:
    """Keep bounded evidence for failures/CI; remove only the session diagnostic directory on local success."""
    if retain:
        return
    if directory.exists():
        shutil.rmtree(directory)


def test_diagnostic_directory_cleanup_distinguishes_success_from_failure(tmp_path: Path) -> None:
    successful = tmp_path / "successful-run"
    successful.mkdir()
    (successful / "manifest.json").write_text("{}\n", encoding="utf-8")
    finish_diagnostic_retention(successful, retain=False)
    assert not successful.exists()

    failed = tmp_path / "failed-run"
    failed.mkdir()
    (failed / "manifest.json").write_text("{}\n", encoding="utf-8")
    finish_diagnostic_retention(failed, retain=True)
    assert (failed / "manifest.json").read_text(encoding="utf-8") == "{}\n"


def finalize_diagnostic_directory(
    directory: Path,
    expected: list[DiagnosticIdentity],
    retention_errors: list[str],
) -> tuple[bool, str | None]:
    entries = []
    for path in sorted(directory.glob("*.entry.json")):
        try:
            entries.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as error:
            retention_errors.append(f"Cannot read {path.name}: {error}")
    try:
        manifest = build_diagnostic_manifest(expected, entries)
        manifest["retention_errors"] = list(retention_errors)
        (directory / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )
        if retention_errors or manifest["identity_issues"]:
            return False, "Diagnostic retention failed: " + json.dumps({
                "errors": retention_errors,
                "identity_issues": manifest["identity_issues"],
            })
        return True, None
    except BaseException as error:
        return False, f"Diagnostic retention failed: {error}"


@pytest.mark.parametrize("finalization_error", (False, True))
def test_diagnostic_finalization_failure_retains_directory_independent_of_test_failures(
    tmp_path: Path, finalization_error: bool,
) -> None:
    directory = tmp_path / "diagnostic"
    directory.mkdir()
    (directory / "manifest.json").write_text("{}\n", encoding="utf-8")
    pytest_failed_count = 0
    finalization_succeeded, finalization_error_text = finalize_diagnostic_directory(
        directory,
        expected=[],
        retention_errors=["injected finalization failure"] if finalization_error else [],
    )
    retain = (
        finalization_succeeded is False
        or pytest_failed_count > 0
    )
    finish_diagnostic_retention(directory, retain=retain)
    assert (directory / "manifest.json").exists() is retain


@pytest.mark.parametrize("runtime", ("powershell", "pwsh"))
def test_partial_malformed_service_evidence_preserves_explicit_unavailable_fields(
    runtime: str, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if os.name != "nt" or executable is None:
        pytest.skip(f"Windows {runtime} runtime is unavailable")
    source = r"""
Set-StrictMode -Version Latest
$partial = [pscustomobject]@{ status = 'failed' }
$winerror = Get-UacpObjectProperty -Object $partial -Name 'winerror' -Default $null
$serviceError = Get-UacpObjectProperty -Object $partial -Name 'error' -Default 'original setup error retained'
$authorityPid = Get-UacpObjectProperty -Object $partial -Name 'authority_pid' -Default 0
$malformed = $null
try {
    $malformed = Get-Content -LiteralPath (Join-Path $EvidenceRoot 'missing.json') -Raw -ErrorAction Stop |
        ConvertFrom-Json -ErrorAction Stop
} catch {
    $malformedError = $_.Exception.Message
}
$record = @{
    winerror = $winerror
    error = $serviceError
    authority_pid = $authorityPid
    malformed_error = $malformedError
}
$record | ConvertTo-Json -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'strict-evidence.json') -Encoding utf8
"""
    result = run_powershell_helpers(executable, tmp_path, source)
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads((tmp_path / "strict-evidence.json").read_text(encoding="utf-8-sig"))
    assert record["winerror"] is None
    assert record["error"] == "original setup error retained"
    assert record["authority_pid"] == 0
    assert record["malformed_error"]


def test_real_passing_test_followed_by_diagnostic_finalization_failure_retains_evidence(
    tmp_path: Path,
) -> None:
    child = tmp_path / "isolated fixture lifecycle"
    child.mkdir()
    (child / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (child / "test_passing_then_finalization.py").write_text(
        "import test_acceptance_assertions as ta\n"
        "def test_passes():\n"
        "    ta.build_diagnostic_manifest = lambda *_args, **_kwargs: (_ for _ in ()).throw("
        "RuntimeError('injected diagnostic finalization failure'))\n",
        encoding="utf-8",
    )
    retained = tmp_path / "retained diagnostic evidence"
    retained.mkdir()
    environment = dict(os.environ)
    environment["UACP_TEST_DIAGNOSTICS_BASE"] = str(retained)
    environment["PYTHONPATH"] = os.pathsep.join((
        str(Path(__file__).resolve().parent),
        str(Path(__file__).resolve().parents[2] / "src"),
    ))
    result = subprocess.run(
        [
            sys.executable, "-m", "pytest", "-q",
            "-c", str(child / "pytest.ini"),
            "--rootdir", str(child),
            "--confcutdir", str(child),
            "--basetemp", str(child / "runtime-temp"),
            "-p", "test_acceptance_assertions",
            "test_passing_then_finalization.py",
        ],
        env=environment,
        cwd=child,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert result.returncode != 0
    assert "injected diagnostic finalization failure" in result.stdout + result.stderr
    directories = list(retained.glob("uacp-ordinary-diagnostics-*"))
    assert len(directories) == 1


@pytest.fixture(scope="session", autouse=True)
def ordinary_diagnostic_retention(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Path]:
    global _diagnostic_directory
    base = Path(os.environ["UACP_TEST_DIAGNOSTICS_BASE"]) if "UACP_TEST_DIAGNOSTICS_BASE" in os.environ else (
        tmp_path_factory.getbasetemp()
    )
    directory = base / diagnostic_directory_name()
    directory.mkdir(parents=True, exist_ok=False)
    _diagnostic_directory = directory
    _retention_errors.clear()
    expected = []
    if os.name == "nt":
        full_module = not request.config.getoption("keyword") and not request.config.getoption("markexpr") and any(
            "::" not in argument and Path(__file__).resolve().is_relative_to(
                (request.config.invocation_params.dir / argument).resolve()
            ) for argument in request.config.args
        )
        if full_module:
            expected = full_diagnostic_expectation()
        else:
            for item in request.session.items:
                identity = diagnostic_identity(item.nodeid)
                if identity is not None:
                    expected.append(identity)
    try:
        yield directory
    finally:
        finalization_succeeded, finalization_error = finalize_diagnostic_directory(
            directory,
            expected,
            _retention_errors,
        )
        _diagnostic_directory = None
        retain = (
            "UACP_TEST_DIAGNOSTICS_BASE" in os.environ
            or request.session.testsfailed > 0
            or not finalization_succeeded
        )
        finish_diagnostic_retention(directory, retain=retain)
        if finalization_error is not None:
            pytest.fail(finalization_error, pytrace=False)


def retain_diagnostic_records(
    executable: str, command: str, stdout: str, returncode: int | None,
) -> None:
    nodeid = os.environ.get("PYTEST_CURRENT_TEST", "").split(" (", 1)[0]
    identity = diagnostic_identity(nodeid)
    runtime = Path(executable).stem.lower()
    for line in stdout.splitlines():
        marker = next((prefix for prefix in DIAGNOSTIC_MARKERS if line.startswith(prefix)), None)
        if marker is None:
            continue
        if _diagnostic_directory is None:
            raise RuntimeError("Diagnostic retention requires its pytest session fixture")
        raw = line.removeprefix(marker)
        kind = DIAGNOSTIC_MARKERS[marker]
        errors = []
        record: dict[str, Any] = {}
        try:
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("Diagnostic must be a JSON object")
            record = value
        except (json.JSONDecodeError, ValueError) as error:
            errors.append(f"Malformed diagnostic: {error}")
        observed_runtime = record.get("runtime")
        edition = observed_runtime.get("edition") if isinstance(observed_runtime, dict) else None
        if (edition is not None or identity is not None) and (
            edition != {"powershell": "Desktop", "pwsh": "Core"}.get(runtime) or edition is None
        ):
            errors.append("Record runtime does not match the launched executable")
        if identity is not None and (
            not isinstance(observed_runtime, dict) or not isinstance(observed_runtime.get("powershell"), str)
        ):
            errors.append("Primary record lacks its PowerShell version")
        if identity is not None:
            if identity["runtime"] != runtime or identity["kind"] != kind:
                errors.append("Record marker or executable mismatches the expected test identity")
            source = {"original": POWERSHELL_REPLACEMENTS, "lifecycle": POWERSHELL_ACL_LIFECYCLE,
                      "untouched": POWERSHELL_ACL_UNTOUCHED, "rename": POWERSHELL_NATIVE_PROOF,
                      "writer": POWERSHELL_WRITER_INTEGRATION}[identity["kind"]]
            if command != source:
                errors.append("Launched source does not match the expected primary diagnostic")
            if identity["layout"] is not None and record.get("layout") != identity["layout"]:
                errors.append("Record layout mismatches the expected test parameter")
            observed_mode = record.get("scenario") if kind == "writer" else record.get("mode")
            if identity["mode"] is not None and observed_mode != identity["mode"]:
                errors.append("Record mode mismatches the expected test parameter")
            expected_class = {"original": "local_helper", "lifecycle": "filesystem_acl_investigation",
                              "untouched": "untouched_parent_control",
                              "rename": "isolated_native_publication_checkpoint",
                              "writer": "integrated_writer_not_native_acceptance"}[kind]
            if record.get("evidence_class") != expected_class:
                errors.append("Record evidence class mismatches the primary diagnostic")
        snapshots = record.get("snapshots", [])
        if "snapshots" in record and not isinstance(snapshots, list):
            errors.append("Malformed diagnostic snapshots: expected a list")
        complete = isinstance(snapshots, list) and len(snapshots) == 4 and all(
            isinstance(snapshot, dict) for snapshot in snapshots
        ) and [
            snapshot.get("generation") for snapshot in snapshots
        ] == [0, 1, 2, 3]
        if complete:
            descriptors = [snapshot.get("destination", snapshot) for snapshot in snapshots]
            complete = all(isinstance(descriptor, dict) and all(
                isinstance(descriptor.get(field), str) and descriptor[field]
                for field in ("raw_sddl", "binary_base64", "owner_sid", "group_sid")
            ) for descriptor in descriptors) and not record.get("capture_errors") and not record.get("errors")
        if kind == "lifecycle":
            cases = record.get("cases", [])
            if not isinstance(cases, list) or any(not isinstance(case, dict) or (
                "generations" in case and not isinstance(case["generations"], list)
            ) for case in cases):
                errors.append("Malformed lifecycle case/generation containers")
            complete = isinstance(cases, list) and len(cases) == 3 and all(
                isinstance(case, dict) and not case.get("errors") and isinstance(
                    case.get("generations", []), list
                ) and [
                    generation.get("generation") for generation in case.get("generations", [])
                    if isinstance(generation, dict)
                ] == [1, 2, 3] for case in cases
            )
            complete = complete and [case.get("mode") for case in cases] == [
                "direct_replace", "writer_uninstrumented", "writer_instrumented",
            ] and not record.get("failures")
        if kind == "rename":
            complete = record.get("checks_complete") is True and not record.get("errors") and bool(record.get("handles"))
        if kind == "writer":
            complete = record.get("checks_complete") is True and not record.get("errors")
        if identity is not None and returncode == 0 and not complete:
            errors.append("Successful primary subprocess emitted incomplete observations")
        identifier = os.urandom(16).hex()
        filename = f"{kind}-{runtime}-{identifier}.json"
        entry = {"nodeid": nodeid, "expected_identity": identity, "kind": kind, "runtime": runtime,
                 "record_file": filename, "record_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                 "command_sha256": hashlib.sha256(command.encode("utf-8")).hexdigest(),
                 "returncode": returncode, "validation_errors": errors,
                 "observations_complete": complete and not errors,
                 "provenance": "pytest test context bound to child launch; raw JSON is unchanged"}
        if identity is not None and identity["mode"] == "direct_replace":
            entry["test_responsibility"] = "platform_characterization_not_native_acceptance"
        try:
            with (_diagnostic_directory / filename).open("x", encoding="utf-8") as stream:
                stream.write(raw)
            with (_diagnostic_directory / f"{identifier}.entry.json").open("x", encoding="utf-8") as stream:
                json.dump(entry, stream, indent=2)
        except OSError as error:
            _retention_errors.append(f"Retention write failed for {filename}: {error}")
        _retention_errors.extend(f"{filename}: {error}" for error in errors)


@pytest.fixture(params=("powershell", "pwsh"))
def powershell_runtime(request: pytest.FixtureRequest) -> str:
    executable = shutil.which(request.param)
    if os.name != "nt" or executable is None:
        pytest.skip(f"Windows {request.param} runtime is unavailable")
    return executable


def run_powershell_helpers(
    executable: str, root: Path, command: str, *, finalization: bool = False,
    initialize_native: bool = True, script_file: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    functions = (
        "Write-UacpJson,Set-UacpProtection,Initialize-UacpEvidenceRoot,"
        "Test-UacpExecutionAdmission,Capture-UacpStartupQueryEvidence,"
        "Capture-UacpPipeSecurityEvidence,Invoke-UacpClientAccessDiagnostic,"
        "Get-UacpObjectProperty,Wait-UacpStartupQueryEvidence,"
        "Wait-UacpFakeEndpointReady,Test-UacpExactQueryAce,"
        "Test-UacpP06IdentityProof,Resolve-UacpFailureAttribution"
    )
    if finalization:
        functions += ",Save-UacpJournal,Save-UacpFinalEvidence"
    environment = {
        **{key: value for key, value in os.environ.items() if key.casefold() != "psmodulepath"},
        "UACP_TEST_ROOT": str(root), "UACP_TEST_FUNCTIONS": functions,
        "UACP_TEST_COORDINATOR": str(Path(__file__).resolve().parents[2] /
                                   "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"),
    }
    bootstrap = POWERSHELL_HELPERS
    if not initialize_native:
        bootstrap = bootstrap.replace("Add-Type -TypeDefinition $Script:NativeCode -ErrorAction Stop\n", "", 1)
        if bootstrap == POWERSHELL_HELPERS:
            raise AssertionError("Native helper initialization statement was not found")
    source = bootstrap + command
    script_created = False
    try:
        if script_file is not None:
            with script_file.open("x", encoding="utf-8") as stream:
                script_created = True
                stream.write(source)
            environment["UACP_TEST_SCRIPT"] = str(script_file)
            source = "& ([scriptblock]::Create([System.IO.File]::ReadAllText($env:UACP_TEST_SCRIPT)))"
        encoded = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
        result = subprocess.run(
            [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            env=environment, capture_output=True, text=True, timeout=30, check=False,
        )
        retain_diagnostic_records(executable, command, result.stdout, result.returncode)
        return result
    except subprocess.TimeoutExpired as error:
        output = error.stdout or b""
        retain_diagnostic_records(executable, command, output.decode("utf-8") if isinstance(output, bytes) else output, None)
        raise
    finally:
        if script_file is not None and script_created:
            script_file.unlink()


@pytest.mark.parametrize("problem", ("preexisting", "reparse", "unsafe"))
def test_powershell_evidence_initialization_refuses_narrow_locations(
    powershell_runtime: str, tmp_path: Path, problem: str,
) -> None:
    result = run_powershell_helpers(powershell_runtime, tmp_path, r"""
$runnerTemp = Join-Path $EvidenceRoot 'runner temp'
New-Item -ItemType Directory -Path $runnerTemp -ErrorAction Stop | Out-Null
$env:RUNNER_TEMP = $runnerTemp
$evidence = Join-Path $runnerTemp 'uacp-acceptance-evidence'
$target = Join-Path $EvidenceRoot 'reparse target'
if ('PROBLEM' -eq 'preexisting') {
    New-Item -ItemType Directory -Path $evidence -ErrorAction Stop | Out-Null
    $candidate = $evidence
} elseif ('PROBLEM' -eq 'reparse') {
    New-Item -ItemType Directory -Path $target -ErrorAction Stop | Out-Null
    New-Item -ItemType Junction -Path $evidence -Target $target -ErrorAction Stop | Out-Null
    $candidate = $evidence
} else {
    $candidate = Join-Path $EvidenceRoot 'arbitrary evidence'
}
try {
    Initialize-UacpEvidenceRoot -Path $candidate
    throw 'Evidence initialization unexpectedly succeeded'
} catch {
    $message = $_.Exception.Message
    if ($message -notmatch 'pre-existing|reparse|unsafe') {
        throw "Unexpected evidence initialization refusal: $message"
    }
    $payload = @{ problem = 'PROBLEM'; refusal = $message }
    $payload | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $EvidenceRoot 'evidence-init-refusal.json') -Encoding utf8
}
""".replace("PROBLEM", problem))
    assert result.returncode == 0, result.stdout + result.stderr
    refusal = json.loads((tmp_path / "evidence-init-refusal.json").read_text(encoding="utf-8-sig"))
    assert refusal["problem"] == problem


@pytest.mark.parametrize("invalid_field", (
    "GITHUB_ACTIONS", "GITHUB_REF", "GITHUB_REPOSITORY", "GITHUB_SHA", "RUNNER_TEMP",
))
def test_powershell_invalid_execution_context_has_no_filesystem_side_effects(
    powershell_runtime: str, tmp_path: Path, invalid_field: str,
) -> None:
    result = run_powershell_helpers(powershell_runtime, tmp_path, r"""
$runnerTemp = Join-Path $EvidenceRoot 'admission runner temp'
New-Item -ItemType Directory -Path $runnerTemp -ErrorAction Stop | Out-Null
$beforeAcl = (Get-Acl -LiteralPath $runnerTemp).Sddl
$evidence = Join-Path $runnerTemp 'uacp-acceptance-evidence'
$env:RUNNER_TEMP = $runnerTemp
$env:GITHUB_ACTIONS = 'true'
$env:RUNNER_ENVIRONMENT = 'github-hosted'
$env:RUNNER_OS = 'Windows'
$env:GITHUB_EVENT_NAME = 'workflow_dispatch'
$env:GITHUB_REPOSITORY = 'Alan-VZ/universal-agent-control-plane'
$env:GITHUB_REF = 'refs/heads/review/lifecycle-authority-containment'
$env:GITHUB_SHA = '1111111111111111111111111111111111111111'
$AuthorizeRunnerProvisioning = $true
$WhatIfPreference = $false
$Script:AdmissionPassed = $false
$reviewedSha = '1111111111111111111111111111111111111111'
if ('INVALID_FIELD' -eq 'GITHUB_ACTIONS') { $env:GITHUB_ACTIONS = 'false' }
elseif ('INVALID_FIELD' -eq 'GITHUB_REF') { $env:GITHUB_REF = 'refs/heads/main' }
elseif ('INVALID_FIELD' -eq 'GITHUB_REPOSITORY') { $env:GITHUB_REPOSITORY = 'other/repository' }
elseif ('INVALID_FIELD' -eq 'GITHUB_SHA') { $env:GITHUB_SHA = '2222222222222222222222222222222222222222' }
elseif ('INVALID_FIELD' -eq 'RUNNER_TEMP') { $env:RUNNER_TEMP = Join-Path $EvidenceRoot 'caller supplied temp' }
try {
    Test-UacpExecutionAdmission -ReviewedSha $reviewedSha -EvidenceRoot $evidence
    throw 'Invalid execution context unexpectedly passed'
} catch {
    $refused = $_.Exception.Message
}
$afterAcl = (Get-Acl -LiteralPath $runnerTemp).Sddl
$files = @((Get-ChildItem -LiteralPath $EvidenceRoot -Recurse -Force -ErrorAction SilentlyContinue |
    ForEach-Object { $_.FullName }))
$evidenceExists = Test-Path -LiteralPath $evidence
@{
    refused = $refused
    evidence_exists = $evidenceExists
    acl_unchanged = ($beforeAcl -ceq $afterAcl)
    files = $files
} | ConvertTo-Json -Depth 5 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'invalid-context-result.json') -Encoding utf8
""".replace("INVALID_FIELD", invalid_field))
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads((tmp_path / "invalid-context-result.json").read_text(encoding="utf-8-sig"))
    assert "Evidence admission refused" in record["refused"]
    assert record["evidence_exists"] is False
    assert record["acl_unchanged"] is True


def test_powershell_coordinator_startup_helpers_are_top_level(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    source = r"""
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:UACP_TEST_COORDINATOR, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | ForEach-Object Message) }
$topLevel = @($ast.EndBlock.Statements |
    Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] } |
    ForEach-Object { $_.Name })
$required = @('Test-UacpExecutionAdmission', 'Initialize-UacpEvidenceRoot', 'Set-UacpProtection')
$missing = @($required | Where-Object { $topLevel -notcontains $_ })
$requiredAssignments = @(
    'HistoricalBaseline', 'ApprovedSourceRevision', 'SourceContract',
    'AdmissionPassed', 'EvidenceInitialized', 'EvidenceInitializationError',
    'SetupDiagnostic'
)
$assignmentCounts = @{}
$missingAssignments = @()
foreach ($scriptName in $requiredAssignments) {
    $matches = @($ast.EndBlock.Statements | Where-Object {
        $_ -is [System.Management.Automation.Language.AssignmentStatementAst] -and
        $_.Left.Extent.Text -ceq ('$Script:' + $scriptName)
    })
    $assignmentCounts[$scriptName] = $matches.Count
    if ($matches.Count -ne 1) { $missingAssignments += $scriptName }
}
@{ top_level = $topLevel; required = $required; missing = $missing;
    assignment_counts = $assignmentCounts; missing_assignments = $missingAssignments } |
    ConvertTo-Json -Depth 5 -Compress |
    Set-Content -LiteralPath $env:UACP_TEST_AST_RECEIPT -Encoding utf8
"""
    environment = {
        **os.environ,
        "UACP_TEST_COORDINATOR": str(coordinator),
        "UACP_TEST_AST_RECEIPT": str(tmp_path / "ast-receipt.json"),
    }
    encoded = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [powershell_runtime, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        env=environment, capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads((tmp_path / "ast-receipt.json").read_text(encoding="utf-8-sig"))
    assert receipt["missing"] == []
    assert receipt["missing_assignments"] == []
    assert all(count == 1 for count in receipt["assignment_counts"].values())
    assert "Test-UacpExecutionAdmission" in receipt["top_level"]
    assert "Initialize-UacpEvidenceRoot" in receipt["top_level"]


def test_actual_coordinator_invalid_admission_has_no_finalization_side_effects(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    runner_temp = tmp_path / "fresh runner temp"
    evidence = runner_temp / "uacp-acceptance-evidence"
    runner_temp.mkdir()
    evidence.mkdir()
    sentinel = evidence / "sentinel.txt"
    sentinel.write_text("unchanged sentinel", encoding="utf-8")
    sentinel_hash_before = hashlib.sha256(sentinel.read_bytes()).hexdigest()

    before_sddl = tmp_path / "before-sddl.txt"
    after_sddl = tmp_path / "after-sddl.txt"
    snapshot_source = "$acl=(Get-Acl -LiteralPath $env:UACP_TEST_EVIDENCE -ErrorAction Stop); Set-Content -LiteralPath $env:UACP_TEST_SDDL -Value $acl.Sddl -Encoding utf8"

    def snapshot(output: Path) -> None:
        environment = {
            **os.environ,
            "UACP_TEST_EVIDENCE": str(evidence),
            "UACP_TEST_SDDL": str(output),
        }
        encoded = base64.b64encode(snapshot_source.encode("utf-16-le")).decode("ascii")
        result = subprocess.run(
            [powershell_runtime, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            env=environment, capture_output=True, text=True, timeout=30, check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    snapshot(before_sddl)

    reviewed_sha = "1" * 40
    environment = {
        **os.environ,
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_ACTIONS": "false",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Windows",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": "Alan-VZ/universal-agent-control-plane",
        "GITHUB_REF": "refs/heads/review/lifecycle-authority-containment",
        "GITHUB_SHA": reviewed_sha,
    }
    result = subprocess.run([
        powershell_runtime, "-NoLogo", "-NoProfile", "-NonInteractive",
        "-File", str(coordinator),
        "-ReviewedSha", reviewed_sha,
        "-FixtureResult", "success",
        "-AuthorizeRunnerProvisioning:$false",
        "-EvidenceRoot", str(evidence),
    ], env=environment, capture_output=True, text=True, timeout=30, check=False)

    assert result.returncode != 0, result.stdout + result.stderr
    snapshot(after_sddl)
    assert sentinel.read_text(encoding="utf-8") == "unchanged sentinel"
    assert hashlib.sha256(sentinel.read_bytes()).hexdigest() == sentinel_hash_before
    assert sorted(path.name for path in evidence.iterdir()) == ["sentinel.txt"]
    assert not (runner_temp / "uacp-evidence-initialization-failure.json").exists()
    assert before_sddl.read_text(encoding="utf-8-sig") == after_sddl.read_text(encoding="utf-8-sig")


def test_powershell_contaminated_parent_does_not_affect_child_standard_modules(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    contaminated = tmp_path / "contaminated parent modules"
    contaminated.mkdir()
    wrong_runtime = shutil.which("pwsh") or powershell_runtime
    parent_path = f"{contaminated};{Path(wrong_runtime).parent / 'Modules'}"
    monkeypatch.setenv("PSModulePath", parent_path)
    result = run_powershell_helpers(powershell_runtime, tmp_path, r"""
if ($env:PSModulePath.Contains('contaminated parent modules')) { throw 'Contaminated parent module path inherited' }
Get-Command Get-Acl, Get-FileHash -ErrorAction Stop | Out-Null
$path = Join-Path $EvidenceRoot 'child standard modules.json'
Write-UacpJson -Path $path -Value @{ generation = 0 }
Write-UacpJson -Path $path -Value @{ generation = 1 }
Get-Acl -LiteralPath $path -ErrorAction Stop | Out-Null
Get-FileHash -LiteralPath $path -ErrorAction Stop | Out-Null
""")
    assert result.returncode == 0, result.stdout + result.stderr
    assert os.environ["PSModulePath"] == parent_path
    assert json.loads((tmp_path / "child standard modules.json").read_text()) == {"generation": 1}


def test_powershell_missing_required_standard_commands_fail_before_writes(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys.modules[__name__], "POWERSHELL_HELPERS",
        "$PSModuleAutoLoadingPreference = 'None'\n" + POWERSHELL_HELPERS,
    )
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, "throw 'Required-command validation did not stop execution'",
    )
    assert result.returncode != 0
    assert "Get-Acl" in result.stdout + result.stderr
    assert list(tmp_path.iterdir()) == []


def test_powershell_actual_json_writer_creates_and_replaces_spaced_paths(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    root = tmp_path / "helper evidence with spaces"
    root.mkdir()
    result = run_powershell_helpers(powershell_runtime, root, POWERSHELL_REPLACEMENTS)
    assert result.returncode == 0, result.stdout + result.stderr
    diagnostic = replacement_diagnostics(result)
    assert [snapshot["generation"] for snapshot in diagnostic["snapshots"]] == [0, 1, 2, 3]
    assert diagnostic["capture_errors"] == []
    assert diagnostic["runtime"]["powershell"]
    assert diagnostic["runtime"]["framework"]
    assert diagnostic["runtime"]["os_kernel_file_version"]
    assert diagnostic["runtime"]["filesystem"]
    query = diagnostic["runtime"]["filesystem_version_query"]
    if diagnostic["runtime"]["filesystem"] == "NTFS":
        assert diagnostic["runtime"]["filesystem_driver_version"]
        assert query["status"] in {"captured", "unavailable"}
        if query["status"] == "unavailable":
            assert query["error"]
    for snapshot in diagnostic["snapshots"]:
        assert snapshot["raw_sddl"]
        assert base64.b64decode(snapshot["binary_base64"], validate=True)
        assert assertions.SID.fullmatch(snapshot["owner_sid"])
        assert assertions.SID.fullmatch(snapshot["group_sid"])
        assert isinstance(snapshot["dacl_protected"], bool)
        assert isinstance(snapshot["control_flags_value"], int)
        assert snapshot["dacl_entries"]
        assert all(isinstance(ace["access_mask"], int) and ace["sid"] for ace in snapshot["dacl_entries"])
    assert json.loads((root / "journal with spaces.json").read_text()) == {
        "generation": 3, "values": [3, 4], "text": "replacement",
    }


def replacement_diagnostics(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    prefix = "UACP_ACL_DIAGNOSTICS="
    records = [line.removeprefix(prefix) for line in result.stdout.splitlines() if line.startswith(prefix)]
    assert len(records) == 1, result.stdout + result.stderr
    return json.loads(records[0])


def run_untouched_control(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> dict[str, Any]:
    root = tmp_path / "helper evidence with spaces"
    root.mkdir()
    monkeypatch.setenv("UACP_TEST_UNTOUCHED_MODE", mode)
    result = run_powershell_helpers(
        powershell_runtime, root, POWERSHELL_ACL_UNTOUCHED,
        script_file=tmp_path / "untouched-helper.ps1",
    )
    records = [line.removeprefix("UACP_ACL_UNTOUCHED=") for line in result.stdout.splitlines()
               if line.startswith("UACP_ACL_UNTOUCHED=")]
    assert len(records) == 1, result.stdout + result.stderr
    diagnostic = json.loads(records[0])
    assert result.returncode == 0, result.stdout + result.stderr
    assert diagnostic["errors"] == []
    assert diagnostic["mode"] == mode
    assert diagnostic["before_creation"]["destination_absent"]
    assert diagnostic["cleanup"] == {"attempted": True, "removed": True, "error": None}
    assert [snapshot["generation"] for snapshot in diagnostic["snapshots"]] == [0, 1, 2, 3]
    phase_names = (
        ("before_replace", "after_replace") if mode == "direct_replace" else (
            "before_prepare", "after_prepare", "before_seal", "after_seal",
            "before_publish", "after_publish", "before_verify", "after_verify",
        )
    )
    assert [(phase["generation"], phase["phase"]) for phase in diagnostic["phases"]] == [
        (generation, phase) for generation in range(1, 4) for phase in phase_names
    ]
    for snapshot in diagnostic["snapshots"][1:]:
        assert snapshot["json_generation"] == snapshot["generation"]
    for phase in diagnostic["phases"]:
        if phase["phase"] == "before_replace":
            assert phase["temporary"]["raw_sddl"]
    if mode == "writer_instrumented":
        assert diagnostic["instrumentation"]["operation_sequence_verified"]
        assert diagnostic["instrumentation"]["executable_tokens_verified"]
        initial = diagnostic["snapshots"][0]["destination"]["normalized_sddl"]
        for phase in diagnostic["phases"]:
            if phase["phase"] == "after_prepare":
                assert phase["temporary_length"] == 0
                assert phase["temporary"]["normalized_sddl"] == initial
            elif phase["phase"] == "after_seal":
                assert phase["temporary_length"] > 0
                assert phase["temporary"]["normalized_sddl"] == initial
            elif phase["phase"] == "after_publish":
                assert phase["session"]["state"] == "published"
                assert phase["destination"]["normalized_sddl"] == initial
    assert list(tmp_path.iterdir()) == []
    return diagnostic


def test_powershell_untouched_parent_preserves_replacement_permissions(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    diagnostic = run_untouched_control(powershell_runtime, tmp_path, monkeypatch, "writer_instrumented")
    before = diagnostic["snapshots"][0]["destination"]["normalized_sddl"]
    assert all(snapshot["destination"]["normalized_sddl"] == before for snapshot in diagnostic["snapshots"][1:])


def characterize_raw_replacement(before: dict[str, Any], after: dict[str, Any]) -> str:
    """Recognize only preservation or the two observed inherited-allow duplication orders."""
    for field in ("owner_sid", "group_sid", "dacl_protected", "dacl_canonical"):
        assert before[field] == after[field], f"Raw replacement changed {field}"
    assert before["control_flags_value"] & ~1024 == after["control_flags_value"] & ~1024
    original, resulting = before["dacl_entries"], after["dacl_entries"]
    encoded = []
    for entries in (original, resulting):
        binaries = []
        for index, entry in enumerate(entries):
            binary = base64.b64decode(entry["binary_base64"], validate=True)
            assert len(binary) >= 8 and int.from_bytes(binary[2:4], "little") == len(binary)
            assert entry["index"] == index and entry["flags_value"] == binary[1]
            assert entry["inherited"] == bool(binary[1] & 16)
            assert entry["type"] in {"AccessAllowed", "AccessDenied"}
            assert binary[0] == {"AccessAllowed": 0, "AccessDenied": 1}[entry["type"]]
            assert entry["access_mask"] == int.from_bytes(binary[4:8], "little", signed=True)
            assert entry["access_mask_hex"] == f"0x{entry['access_mask'] & 0xffffffff:08X}"
            flag_names = [(1, "ObjectInherit"), (2, "ContainerInherit"), (4, "NoPropagateInherit"),
                          (8, "InheritOnly"), (16, "Inherited"), (64, "SuccessfulAccess"), (128, "FailedAccess")]
            assert binary[1] & ~223 == 0
            assert entry["flags"] == (", ".join(name for flag, name in flag_names if binary[1] & flag) or "None")
            sid = binary[8:]
            assert len(sid) == 8 + sid[1] * 4
            decoded_sid = "S-" + str(sid[0]) + "-" + str(int.from_bytes(sid[2:8], "big"))
            decoded_sid += "".join("-" + str(int.from_bytes(sid[offset:offset + 4], "little"))
                                   for offset in range(8, len(sid), 4))
            assert entry["sid"] == decoded_sid
            for field, flag in (("object_inherit", 1), ("container_inherit", 2),
                                ("no_propagate", 4), ("inherit_only", 8)):
                assert entry[field] == bool(binary[1] & flag)
            binaries.append(binary)
        encoded.append(binaries)
    if encoded[0] == encoded[1]:
        assert before["normalized_sddl"] == after["normalized_sddl"]
        assert original == resulting
        return "preserved"
    assert len(original) == 3 and all(entry["type"] == "AccessAllowed" and entry["inherited"] for entry in original)
    assert all(binary[0] == 0 for binary in encoded[0])
    explicit = [binary[:1] + bytes([binary[1] & ~16]) + binary[2:] for binary in encoded[0]]
    expected_orders = [explicit]
    if [entry["sid"] for entry in original] == ["S-1-5-18", "S-1-5-32-544", "S-1-3-4"]:
        expected_orders.append([explicit[2], explicit[0], explicit[1]])
    assert encoded[1] in [order + encoded[0] for order in expected_orders], "Unrecognized raw ACE structure/order"
    for index, entry in enumerate(resulting):
        source = original[index % len(original)] if index >= len(original) else (
            original[2] if index == 0 and entry["sid"] == "S-1-3-4" else
            original[0] if index == 1 and entry["sid"] == "S-1-5-18" else
            original[1] if index == 2 and entry["sid"] == "S-1-5-32-544" else original[index]
        )
        for field in ("type", "sid", "access_mask", "access_mask_hex",
                      "container_inherit", "object_inherit", "inherit_only", "no_propagate"):
            assert source[field] == entry[field], f"Unrecognized raw ACE {field}"
    return ("inherited_allow_duplication_owner_rights_first"
            if encoded[1][:3] == [explicit[2], explicit[0], explicit[1]]
            else "inherited_allow_duplication")


def test_powershell_raw_replace_characterization(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    diagnostic = run_untouched_control(powershell_runtime, tmp_path, monkeypatch, "direct_replace")
    before = diagnostic["snapshots"][0]["destination"]
    outcomes = [characterize_raw_replacement(before, snapshot["destination"]) for snapshot in diagnostic["snapshots"][1:]]
    assert len(set(outcomes)) == 1, "Raw replacement behavior changed between generations"
    first_replacement = diagnostic["snapshots"][1]["destination"]
    assert all(snapshot["destination"]["normalized_sddl"] == first_replacement["normalized_sddl"] and
               snapshot["destination"]["dacl_entries"] == first_replacement["dacl_entries"]
               for snapshot in diagnostic["snapshots"][2:]), "Raw replacement ACEs grew after generation 1"
    # Assessment is separate from the immutable raw observation.
    assert _diagnostic_directory is not None
    nodeid = os.environ["PYTEST_CURRENT_TEST"].split(" (", 1)[0]
    entries = [json.loads(path.read_text(encoding="utf-8")) for path in _diagnostic_directory.glob("*.entry.json")]
    matching = [entry for entry in entries if entry["nodeid"] == nodeid]
    assert len(matching) == 1
    assessment = {"nodeid": nodeid, "record_file": matching[0]["record_file"],
                  "record_sha256": matching[0]["record_sha256"],
                  "test_responsibility": "platform_characterization_not_native_acceptance", "outcomes": outcomes,
                  "permission_comparison_passed": outcomes[0] == "preserved"}
    with (_diagnostic_directory / f"raw-assessment-{os.urandom(16).hex()}.json").open("x", encoding="utf-8") as stream:
        json.dump(assessment, stream, indent=2)


@pytest.mark.parametrize("mutation", ("none", "owner-rights-first", "flags", "sid", "mask", "type", "ordering", "extra"))
def test_raw_characterization_rejects_unknown_ace_variations(mutation: str) -> None:
    original = []
    for index, (sid, encoded) in enumerate((
        ("S-1-5-18", "ABAUAP8BHwABAQAAAAAABRIAAAA="),
        ("S-1-5-32-544", "ABAYAP8BHwABAgAAAAAABSAAAAAgAgAA"),
        ("S-1-3-4", "ABAUAP8BHwABAQAAAAAAAwQAAAA="),
    )):
        original.append({"index": index, "type": "AccessAllowed", "sid": sid, "access_mask": 2032127,
                         "access_mask_hex": "0x001F01FF", "binary_base64": encoded, "flags_value": 16,
                         "flags": "Inherited", "inherited": True, "object_inherit": False,
                         "container_inherit": False, "no_propagate": False, "inherit_only": False})
    before = {"owner_sid": "S-1-5-18", "group_sid": "S-1-5-32-544", "dacl_protected": False,
              "dacl_canonical": True, "control_flags_value": 32772, "normalized_sddl": "original",
              "dacl_entries": original}
    after = copy.deepcopy(before)
    explicit = copy.deepcopy(original)
    for entry in explicit:
        binary = base64.b64decode(entry["binary_base64"])
        entry.update(binary_base64=base64.b64encode(binary[:1] + b"\0" + binary[2:]).decode(),
                     flags_value=0, flags="None", inherited=False)
    after.update(dacl_entries=explicit + copy.deepcopy(original), normalized_sddl="duplicated",
                 control_flags_value=33796)
    for index, entry in enumerate(after["dacl_entries"]):
        entry["index"] = index
    if mutation == "none":
        assert characterize_raw_replacement(before, after) == "inherited_allow_duplication"
        return
    if mutation == "owner-rights-first":
        after["dacl_entries"][:3] = [after["dacl_entries"][2], after["dacl_entries"][0], after["dacl_entries"][1]]
        for index, entry in enumerate(after["dacl_entries"]):
            entry["index"] = index
        assert characterize_raw_replacement(before, after) == "inherited_allow_duplication_owner_rights_first"
        return
    if mutation == "ordering":
        after["dacl_entries"][0], after["dacl_entries"][1] = after["dacl_entries"][1], after["dacl_entries"][0]
        for index, entry in enumerate(after["dacl_entries"]):
            entry["index"] = index
    elif mutation == "extra":
        entry = copy.deepcopy(after["dacl_entries"][-1])
        entry["index"] += 1
        after["dacl_entries"].append(entry)
    else:
        entry = after["dacl_entries"][0]
        binary = bytearray(base64.b64decode(entry["binary_base64"]))
        if mutation == "flags":
            entry.update(flags_value=1, flags="ObjectInherit", object_inherit=True)
            binary[1] = 1
        elif mutation == "sid":
            entry["sid"] = "S-1-5-19"
            binary[-4:] = (19).to_bytes(4, "little")
        elif mutation == "mask":
            entry.update(access_mask=1, access_mask_hex="0x00000001")
            binary[4:8] = (1).to_bytes(4, "little")
        else:
            entry["type"] = "AccessDenied"
            binary[0] = 1
        entry["binary_base64"] = base64.b64encode(binary).decode()
    with pytest.raises(AssertionError):
        characterize_raw_replacement(before, after)


@pytest.mark.parametrize("scenario", RENAME_SCENARIOS)
def test_powershell_native_publication_checkpoint(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    monkeypatch.setenv("UACP_TEST_RENAME_SCENARIO", scenario)
    monkeypatch.setenv("UACP_TEST_ACL_SID", "S-1-5-21-" + "-".join(
        str(int.from_bytes(os.urandom(4), "little")) for _ in range(3)
    ) + "-424242")
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, POWERSHELL_NATIVE_PROOF, script_file=tmp_path / "native-proof.ps1",
    )
    records = [line.removeprefix("UACP_NATIVE_PROOF=") for line in result.stdout.splitlines() if line.startswith("UACP_NATIVE_PROOF=")]
    assert len(records) == 1, result.stdout + result.stderr
    record = json.loads(records[0])
    assert result.returncode == 0, result.stdout + result.stderr
    assert record["checks_complete"] and record["errors"] == []
    assert all(item["disposed"] and item["opened"] == item["closed"] and
               not item["temporary_remaining"] and item["cleanup_errors"] == [] for item in record["handles"])
    assert all(not item["guard_remaining"] for item in record["handles"] if item["guard_owned"])
    assert record["structure"] == {
        "pointer_bytes": 8, "root_offset": 8, "length_offset": 16, "name_offset": 20,
        "header_size": 24, "union_bytes": 4, "filename_encoding": "UTF-16LE",
        "filename_length_includes_terminator": False,
    }
    assert re.fullmatch("[a-f0-9]{64}", record["native_source_sha256"])
    successful = scenario in {"untouched", "inherited", "protected_parent", "protected_file", "creation",
                              "conflict", "required_owner"}
    if successful:
        assert record["result"]["state"] == "published" and record["result"]["api_succeeded"]
        assert record["result"]["phase"] == "verified" and record["result"]["observation_error"] is None
        assert record["staged_length_before_content"] == 0
        assert record["staged_native_sddl"] == record["result"]["expected_sddl"] == record["result"]["published_sddl"]
        assert record["after"]["normalized_sddl"] == record["staged_before_content"]["normalized_sddl"]
        if scenario == "required_owner":
            assert record["expected_owner_sid"] == "S-1-5-32-544"
            assert record["staged_before_content"]["owner_sid"] == record["published_owner_sid"] == "S-1-5-32-544"
            assert record["before"]["group_sid"] == record["after"]["group_sid"]
            assert record["before"]["dacl_entries"] == record["after"]["dacl_entries"]
            assert record["owner_transition_observed"] == (
                record["initial_owner_sid"] != record["published_owner_sid"]
            )
        elif scenario != "creation":
            assert record["after"]["normalized_sddl"] == record["before"]["normalized_sddl"]
        assert json.loads((tmp_path / "native case" / "journal with spaces.json").read_text()) == {"generation": 1}
    else:
        assert record["expected_failure"]["message"]
        if scenario == "verification":
            assert record["result"]["state"] == "published" and record["result"]["api_succeeded"]
            assert record["result"]["phase"] == "verification"
            assert "verification failed" in record["expected_failure"]["message"]
        elif scenario == "observation":
            assert record["result"]["state"] == "indeterminate" and record["result"]["api_succeeded"]
            assert "unavailable for verification" in record["expected_failure"]["message"]
            assert json.loads((tmp_path / "native case" / "moved-published.json").read_text()) == {"generation": 1}
        else:
            assert record["result"]["state"] == "not_published" and not record["result"]["api_succeeded"]
            if scenario in {"locked", "permission"}:
                assert json.loads((tmp_path / "native case" / "journal with spaces.json").read_text()) == {"generation": 0}
                assert record["expected_failure"]["code"] in ({5, 32} if scenario == "locked" else {5})
            if scenario == "staging_failure":
                assert record["expected_failure"]["phase"] == "stage"
                assert record["expected_failure"]["code"] != 0
                assert record["staged_length_at_failure"] == 0
                assert record["payload_written_before_security"] is False
                assert record["before"]["normalized_sddl"] == record["after"]["normalized_sddl"]
                assert json.loads((tmp_path / "native case" / "journal with spaces.json").read_text()) == {"generation": 0}
            if scenario == "stale":
                assert record["conflicting_guard"] == "unidentified guard: preserve"
                assert not record["handles"][-1]["guard_owned"]
                assert record["expected_failure"]["code"] in {80, 183}
            if scenario in {"links", "reparse", "unsupported"}:
                assert record["expected_failure"]["code"] == 0
                assert {"links": "Multiple links", "reparse": "Reparse", "unsupported": "Unsupported destination"}[scenario] in record["expected_failure"]["message"]
    if scenario in {"inherited", "protected_parent", "protected_file"}:
        sid = os.environ["UACP_TEST_ACL_SID"]
        assert record["synthetic_sid"] == sid
        assert [ace for ace in record["parent_before_grant_removal"]["dacl_entries"] if ace["sid"] == sid]
        child_grants = [ace for ace in record["child_before_grant_removal"]["dacl_entries"] if ace["sid"] == sid]
        if scenario == "protected_file":
            assert child_grants == []
        else:
            assert child_grants and all(ace["inherited"] for ace in child_grants)
        assert not [ace for ace in record["parent_after_removal"]["dacl_entries"] if ace["sid"] == sid]
        assert not [ace for ace in record["child_after_removal"]["dacl_entries"] if ace["sid"] == sid]
    if scenario == "conflict":
        assert record["expected_failure"]["code"] in {80, 183}
        assert not record["handles"][0]["guard_owned"]
    for path in (tmp_path / "native case").rglob("*.tmp"):
        pytest.fail(f"Native helper left temporary file: {path}")


@pytest.mark.parametrize("scenario", WRITER_SCENARIOS)
def test_powershell_integrated_writer_contract(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    monkeypatch.setenv("UACP_TEST_WRITER_SCENARIO", scenario)
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, POWERSHELL_WRITER_INTEGRATION,
        finalization=scenario in {"finalization_after_writer_failure", "early_finalization_initializes_helper"},
        initialize_native=scenario != "early_finalization_initializes_helper",
        script_file=tmp_path / "writer-integration.ps1",
    )
    records = [line.removeprefix("UACP_WRITER_INTEGRATION=") for line in result.stdout.splitlines()
               if line.startswith("UACP_WRITER_INTEGRATION=")]
    assert len(records) == 1, result.stdout + result.stderr
    record = json.loads(records[0])
    assert record["checks_complete"] and record["errors"] == [], record
    assert record["scenario"] == scenario

    if scenario == "managed_owner":
        assert result.returncode == 0, result.stdout + result.stderr
        if record["failure"] is not None:
            assert record["failure"]["state"] == "not_published"
            assert record["failure"]["phase"] == "stage", record["failure"]
            assert record["failure"]["api_succeeded"] is False
            assert record["before"]["normalized_sddl"] == record["after"]["normalized_sddl"]
            assert record["json"] == {"generation": 0}
            assert record["temporary_files"] == []
            pytest.fail("Managed Administrators-owner requirement was refused: " + record["failure"]["message"])
        assert record["required_owner_sid"] == record["after"]["owner_sid"] == "S-1-5-32-544"
        assert record["before"]["group_sid"] == record["after"]["group_sid"]
        assert record["before"]["dacl_entries"] == record["after"]["dacl_entries"]
        assert record["after"]["normalized_sddl"] == record["before"]["expected_writer_sddl"]
        assert record["owner_transition_observed"] == (
            record["before"]["owner_sid"] != record["after"]["owner_sid"]
        )
        assert record["json"] == {"generation": 1, "text": "managed owner result"}
        path = tmp_path / "managed install" / "managed journal.json"
        assert not path.read_bytes().startswith(b"\xef\xbb\xbf")
    elif scenario == "early_finalization_initializes_helper":
        assert result.returncode == 0, result.stdout + result.stderr
        assert record["helper_initialized_before"] is False
        assert record["helper_initialized_after"] is True
        assert record["journal_exists"] and record["cleanup_exists"] and record["observations_exists"]
        assert record["cleanup_errors"] == [] and record["errors"] == []
    elif scenario == "staged_security_failure":
        assert result.returncode == 0, result.stdout + result.stderr
        assert record["failure"]["state"] == "not_published"
        assert record["failure"]["phase"] == "stage", record["failure"]
        assert record["failure"]["api_succeeded"] is False
        assert record["stage_length_at_failure"] == 0
        assert record["after"]["normalized_sddl"] == record["before"]["normalized_sddl"]
        assert record["destination_json"] == {"generation": 0}
        assert record["temporary_files"] == []
        assert all("UACP_PRIVATE_PAYLOAD_MUST_NOT_BE_STAGED" not in path.read_text(
            encoding="utf-8", errors="replace"
        ) for path in tmp_path.rglob("*") if path.is_file())
    elif scenario == "directory_trust_refusal":
        assert result.returncode == 0, result.stdout + result.stderr
        assert record["failure"]["state"] == "not_published"
        assert record["failure"]["phase"] == "support_checks"
        assert record["failure"]["api_succeeded"] is False
        assert record["destination"] in record["failure"]["message"]
        assert record["checked_directory"] in record["failure"]["message"]
        assert record["service_style_sid"] in record["failure"]["message"]
        assert "access_mask=0x001201BF" in record["failure"]["message"]
        assert "ace_flags=None (0x00)" in record["failure"]["message"]
        assert record["before"]["normalized_sddl"] == record["after"]["normalized_sddl"]
        assert record["destination_json"] == {"generation": 0}
        assert record["temporary_files"] == []
    elif scenario == "state_acl_reorder":
        assert result.returncode == 0, result.stdout + result.stderr
        full_control = 0x001F01FF
        root_before = record["root_before_publication"]
        assert root_before["owner_sid"] == root_before["group_sid"] == "S-1-5-32-544"
        assert root_before["dacl_protected"]
        assert {
            (entry["type"], entry["sid"], entry["access_mask"], entry["flags_value"], entry["inherited"])
            for entry in root_before["dacl_entries"]
        } == {
            ("AccessAllowed", "S-1-5-18", full_control, 3, False),
            ("AccessAllowed", "S-1-5-32-544", full_control, 3, False),
        }
        assert record["config_before_parent_change"]["owner_sid"] == "S-1-5-32-544"
        config_before = record["config_before_parent_change"]
        assert config_before["owner_sid"] == config_before["group_sid"] == "S-1-5-32-544"
        assert config_before["dacl_protected"]
        config_aces = {
            (entry["type"], entry["sid"], entry["access_mask"], entry["flags_value"], entry["inherited"])
            for entry in config_before["dacl_entries"]
        }
        expected_config_aces = {
            ("AccessAllowed", "S-1-5-18", full_control, 0, False),
            ("AccessAllowed", "S-1-5-32-544", full_control, 0, False),
        }
        expected_config_aces.update(
            ("AccessAllowed", sid, 0x1200A9, 0, False) for sid in record["role_sids"].values()
        )
        assert config_aces == expected_config_aces
        root_after = record["root_after_service_grant"]
        assert root_after["owner_sid"] == root_after["group_sid"] == "S-1-5-32-544"
        assert root_after["dacl_protected"]
        root_after_aces = {
            (entry["type"], entry["sid"], entry["access_mask"], entry["flags_value"], entry["inherited"])
            for entry in root_after["dacl_entries"]
        }
        expected_state_aces = {
            ("AccessAllowed", "S-1-5-18", full_control, 3, False),
            ("AccessAllowed", "S-1-5-32-544", full_control, 3, False),
            ("AccessAllowed", record["authority_sid"], 0x1201BF, 0, False),
            ("AccessAllowed", record["authority_sid"], 0x1301BF, 11, False),
        }
        expected_state_aces.update(
            ("AccessAllowed", sid, 0x1200A0, 0, False)
            for role, sid in record["role_sids"].items() if role != "authority"
        )
        assert root_after_aces == expected_state_aces
        assert record["config_before_parent_change"]["binary_base64"] == \
            record["config_after_parent_change"]["binary_base64"]
        assert record["config_before_parent_change"]["owner_sid"] == \
            record["config_after_parent_change"]["owner_sid"]
        assert record["config_before_parent_change"]["dacl_protected"] == \
            record["config_after_parent_change"]["dacl_protected"]
        assert record["contents_before_parent_change"] == record["contents_after_parent_change"]
        assert record["config_json"] == {
            "protocol_version": 1, "authority_sid": record["authority_sid"],
            "validator_sid": record["validator_sid"],
        }
        assert record["temporary_files"] == []
    elif scenario == "published_verification_failure":
        assert result.returncode == 0, result.stdout + result.stderr
        assert record["failure"]["state"] == "published"
        assert record["failure"]["phase"] == "verification"
        assert record["failure"]["api_succeeded"] is True
        assert record["destination_exists"] and record["destination_json"]["generation"] == 1
        assert record["temporary_files"] == []
    elif scenario == "indeterminate_publication_failure":
        assert result.returncode == 0, result.stdout + result.stderr
        assert record["failure"]["state"] == "indeterminate"
        assert record["failure"]["api_succeeded"] is True
        assert not record["destination_exists"] and record["moved_exists"]
        assert record["moved_json"]["generation"] == 1
        assert record["temporary_files"] == []
    else:
        assert result.returncode == 1, result.stdout + result.stderr
        assert record["journal_text"] == '{"original":true}'
        assert record["cleanup_exists"] and record["observations_exists"]
        assert any("publication_state=not_published" in error for error in record["journal_errors"])
        assert any("publication_state=not_published" in error for error in record["cleanup_errors"])


def test_authority_config_is_published_before_state_service_acl() -> None:
    coordinator = (Path(__file__).resolve().parents[2] / "scripts" /
                   "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1").read_text(
                       encoding="utf-8"
                   )
    root_creation = coordinator.index(
        "foreach ($path in @($Script:InstallRoot, $Script:StateRoot, $Script:BuildRoot, $Script:ScratchRoot))"
    )
    config_write = coordinator.index("Write-UacpJson -Path $configPath -Value $config")
    config_protection = coordinator.index(
        "Set-UacpProtection -Path $configPath -Sddl", config_write
    )
    state_writer_grant = coordinator.index(
        "Set-UacpProtection -Path $Script:StateRoot -Sddl $stateAcl"
    )
    inventory_creation = coordinator.index(
        "New-Item -ItemType Directory -Path (Join-Path $Script:StateRoot 'inventories')"
    )
    assert root_creation < config_write < config_protection < state_writer_grant < inventory_creation
    assert "Set-UacpProtection -Path $Path -Sddl 'O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'" in coordinator
    assert "A;OICIIO;0x1301bf;;;" in coordinator
    assert "$stateAclSddl += '(A;OICIIO;0x1301bf;;;' + $authoritySid + ')'" in POWERSHELL_WRITER_INTEGRATION


@pytest.mark.parametrize("problem", ("missing", "duplicate", "mismatch"))
def test_diagnostic_manifest_checks_identities_not_file_count(problem: str) -> None:
    expected = full_diagnostic_expectation()
    entries = [{"expected_identity": identity, "record_file": f"{index}.json",
                "validation_errors": [], "observations_complete": True}
               for index, identity in enumerate(expected)]
    if problem == "missing":
        entries.pop()
    elif problem == "duplicate":
        entries[-1] = copy.deepcopy(entries[0])
        entries[-1]["record_file"] = "different-file-same-identity.json"
    else:
        entries[-1]["validation_errors"] = ["Record runtime mismatches the launched executable"]
    manifest = build_diagnostic_manifest(expected, entries)
    assert not manifest["identities_complete"]
    assert manifest["identity_issues"]
    assert len(manifest["entries"]) == len(entries)


@pytest.mark.parametrize("problem", ("kind", "layout", "mode", "source"))
def test_diagnostic_retention_rejects_mismatched_test_runtime_record_combinations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str,
) -> None:
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "_diagnostic_directory", tmp_path)
    errors: list[str] = []
    monkeypatch.setattr(module, "_retention_errors", errors)
    name, kind = next(iter(PRIMARY_DIAGNOSTICS.items()))
    parameters = "pwsh"
    record = {"evidence_class": "local_helper", "runtime": {"edition": "Core"}, "snapshots": []}
    marker = "UACP_ACL_DIAGNOSTICS="
    command = POWERSHELL_REPLACEMENTS
    if problem == "kind":
        marker = "UACP_ACL_LIFECYCLE="
    elif problem == "layout":
        name = next(name for name, kind in PRIMARY_DIAGNOSTICS.items() if kind == "lifecycle")
        parameters += "-inherited"
        record.update(evidence_class="filesystem_acl_investigation", layout="protected_parent")
        marker, command = "UACP_ACL_LIFECYCLE=", POWERSHELL_ACL_LIFECYCLE
    elif problem == "mode":
        name = next(name for name, kind in PRIMARY_DIAGNOSTICS.items() if kind == "untouched")
        parameters += "-writer_instrumented"
        record.update(evidence_class="untouched_parent_control", mode="direct_replace")
        marker, command = "UACP_ACL_UNTOUCHED=", POWERSHELL_ACL_UNTOUCHED
    else:
        command += "\n# different source"
    monkeypatch.setenv("PYTEST_CURRENT_TEST", f"{name}[{parameters}] (call)")
    retain_diagnostic_records("pwsh.exe", command, marker + json.dumps(record), 1)
    assert errors
    metadata = [json.loads(path.read_text()) for path in tmp_path.glob("*.entry.json")]
    expected = diagnostic_identity(f"{name}[{parameters}]")
    assert expected is not None
    assert not build_diagnostic_manifest([expected], metadata)["identities_complete"]
    assert json.loads((tmp_path / metadata[0]["record_file"]).read_text()) == record


@pytest.mark.parametrize("problem", ("malformed", "structure", "runtime", "write"))
def test_diagnostic_retention_preserves_valid_records_after_another_record_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str,
) -> None:
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "_diagnostic_directory", tmp_path)
    errors: list[str] = []
    monkeypatch.setattr(module, "_retention_errors", errors)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_retention_fixture (call)")
    valid = '{"runtime":{"edition":"Core","powershell":"7.7.0"},"snapshots":[]}'
    invalid = "not JSON" if problem == "malformed" else valid.replace('"Core"', '"Desktop"')
    if problem == "structure":
        invalid = valid.replace('"snapshots":[]', '"snapshots":null')
    if problem == "write":
        original_open = Path.open
        attempts = 0

        def fail_first_write(path: Path, *args: Any, **kwargs: Any) -> Any:
            nonlocal attempts
            if path.parent == tmp_path and args and args[0] == "x":
                attempts += 1
                if attempts == 1:
                    raise OSError("Injected first-record write failure")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", fail_first_write)
        invalid = valid
    retain_diagnostic_records("pwsh.exe", "fixture", "\n".join(
        "UACP_ACL_DIAGNOSTICS=" + raw for raw in (invalid, valid)
    ), 1)
    assert errors
    metadata = [json.loads(path.read_text()) for path in tmp_path.glob("*.entry.json")]
    surviving = [entry for entry in metadata if not entry["validation_errors"]]
    assert surviving
    assert (tmp_path / surviving[-1]["record_file"]).read_text() == valid
    assert surviving[-1]["returncode"] == 1


@pytest.mark.parametrize("outcome", ("pass", "fail"))
@pytest.mark.parametrize("contamination", ("clean", "options", "plugins"))
def test_powershell_records_survive_normally_captured_passing_and_failing_pytest(
    powershell_runtime: str, tmp_path: Path, outcome: str, contamination: str,
) -> None:
    command = POWERSHELL_ACL_HELPERS + r"""
$path = Join-Path $EvidenceRoot 'retention fixture.json'
Write-UacpJson -Path $path -Value @{ generation = 0 }
$record = @{ evidence_class = 'retention_fixture'; runtime = Get-UacpRuntimeSnapshot -Path $path;
    snapshots = @((Get-UacpAclSnapshot -Path $path -Generation 0)); capture_errors = @() }
Write-Output ('UACP_ACL_DIAGNOSTICS=' + ($record | ConvertTo-Json -Depth 12 -Compress))
"""
    source = (
        "import os\nfrom pathlib import Path\n"
        "from test_acceptance_assertions import run_powershell_helpers\n"
        "def test_retention_case(tmp_path):\n"
        f"    result = run_powershell_helpers(os.environ['UACP_RETENTION_RUNTIME'], tmp_path, {command!r})\n"
        "    print(result.stdout)\n"
        "    assert result.returncode == 0, result.stdout + result.stderr\n"
        "    raw = next(line.removeprefix('UACP_ACL_DIAGNOSTICS=') for line in result.stdout.splitlines() if line.startswith('UACP_ACL_DIAGNOSTICS='))\n"
        "    Path(os.environ['UACP_RETENTION_ORIGINAL']).write_text(raw, encoding='utf-8')\n"
        f"    assert {outcome == 'pass'!r}, 'deliberate post-capture assertion failure'\n"
    )
    child = tmp_path / "isolated child"
    child.mkdir()
    config = child / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    test_file = child / "test_retention_case.py"
    test_file.write_text(source, encoding="utf-8")
    assert _diagnostic_directory is not None
    retained = _diagnostic_directory / "nested" / f"{Path(powershell_runtime).stem}-{contamination}-{outcome}"
    retained.mkdir(parents=True, exist_ok=False)
    inherited = dict(os.environ)
    if contamination == "options":
        inherited["PYTEST_ADDOPTS"] = "--rootdir=C:\\ -s C:\\must-not-collect.py"
    if contamination == "plugins":
        inherited["PYTEST_PLUGINS"] = "must_not_import_checkpoint_plugin"
    environment = {**{key: value for key, value in inherited.items() if key.casefold() not in {
                       "pytest_addopts", "pytest_plugins", "pytest_current_test",
                       "pytest_disable_plugin_autoload",
                   }}, "UACP_RETENTION_RUNTIME": powershell_runtime,
                   "UACP_RETENTION_ORIGINAL": str(tmp_path / "original-stdout-body.txt"),
                   "UACP_TEST_DIAGNOSTICS_BASE": str(retained),
                   "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    environment["PYTHONPATH"] = os.pathsep.join((str(Path(__file__).parent),
                                               str(Path(__file__).resolve().parents[2] / "src")))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-c", str(config), "--rootdir", str(child),
         "--confcutdir", str(child), "--basetemp", str(child / "runtime-temp"),
         "--noconftest", "-p", "test_acceptance_assertions",
         "test_retention_case.py::test_retention_case"], env=environment, cwd=child,
        capture_output=True, text=True, timeout=45, check=False,
    )
    assert result.returncode == (0 if outcome == "pass" else 1), result.stdout + result.stderr
    if outcome == "pass":
        assert "UACP_ACL_DIAGNOSTICS=" not in result.stdout
    directory = retained / diagnostic_directory_name()
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["identities_complete"] and manifest["retention_errors"] == []
    assert len(manifest["entries"]) == 1
    entry = manifest["entries"][0]
    raw = (directory / entry["record_file"]).read_bytes()
    assert raw == (tmp_path / "original-stdout-body.txt").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == entry["record_sha256"]
    assert json.loads(raw)["snapshots"][0]["generation"] == 0
    (retained / "context.json").write_text(json.dumps({
        "parent_nodeid": os.environ["PYTEST_CURRENT_TEST"].split(" (", 1)[0],
        "runtime": Path(powershell_runtime).stem, "outcome": outcome, "contamination": contamination,
        "child_returncode": result.returncode, "generated_source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "record_file": f"{diagnostic_directory_name()}/{entry['record_file']}",
        "record_sha256": entry["record_sha256"],
        "evidence_class": "nested_retention_not_native_acceptance",
    }, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("layout", ("inherited", "protected_parent", "protected_file"))
def test_powershell_acl_lifecycle_captures_controls_and_preserves_permissions(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str,
) -> None:
    parts = [int.from_bytes(os.urandom(4), "little") for _ in range(3)]
    sid = "S-1-5-21-" + "-".join(str(part) for part in parts) + "-424242"
    monkeypatch.setenv("UACP_TEST_ACL_LAYOUT", layout)
    monkeypatch.setenv("UACP_TEST_ACL_SID", sid)
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, POWERSHELL_ACL_LIFECYCLE,
        script_file=tmp_path / "lifecycle-helper.ps1",
    )
    records = [line.removeprefix("UACP_ACL_LIFECYCLE=") for line in result.stdout.splitlines()
               if line.startswith("UACP_ACL_LIFECYCLE=")]
    assert len(records) == 1, result.stdout + result.stderr
    diagnostic = json.loads(records[0])
    # Retain captures before any strict comparison can fail, including on successful local runs.
    print("UACP_ACL_LIFECYCLE=" + json.dumps(diagnostic, separators=(",", ":")))
    assert result.returncode == 0, result.stdout + result.stderr
    assert diagnostic["failures"] == []
    assert diagnostic["comparison_failures"] == []
    assert diagnostic["instrumentation"]["operation_sequence_verified"]
    assert diagnostic["instrumentation"]["executable_tokens_verified"]
    assert diagnostic["instrumentation"]["observation_count"] == 8
    assert [case["mode"] for case in diagnostic["cases"]] == [
        "direct_replace", "writer_uninstrumented", "writer_instrumented",
    ]
    owner_sid = "S-1-5-32-544"
    for case in diagnostic["cases"]:
        assert case["errors"] == []
        assert case["blocked_generations"] == []
        assert case["cleanup"] == {"attempted": True, "removed": True, "error": None}
        assert [generation["generation"] for generation in case["generations"]] == [1, 2, 3]
        assert case["parent_with_grant"]["dacl_protected"] == (layout != "inherited")
        assert case["initial"]["dacl_protected"] == (layout == "protected_file")
        initial_grants = [ace for ace in case["initial"]["dacl_entries"] if ace["sid"] == sid]
        if layout == "protected_file":
            assert initial_grants == []
        else:
            assert initial_grants and all(ace["inherited"] for ace in initial_grants)
        persistence = case["persistence"]
        assert not [ace for ace in persistence["parent_after_removal"]["dacl_entries"] if ace["sid"] == sid]
        assert persistence["inherited"] == []
        assert persistence["explicit"] == [], "Synthetic ACE persisted after parent-grant removal"
        for generation in case["generations"]:
            assert generation["operation_error"] is None
            assert generation["json_generation"] == generation["generation"]
            before = generation["before"]["normalized_sddl"]
            if case["mode"] != "direct_replace":
                before = generation["before"]["expected_writer_sddl"]
                assert generation["after"]["owner_sid"] == owner_sid
            assert before == generation["after"]["normalized_sddl"], (
                f"{case['mode']} changed permissions at generation {generation['generation']}"
            )
        if case["mode"] == "writer_uninstrumented":
            assert case["phases"] == []
        else:
            phases = (["before_replace", "after_replace"] if case["mode"] == "direct_replace" else [
                "before_prepare", "after_prepare", "before_seal", "after_seal",
                "before_publish", "after_publish", "before_verify", "after_verify",
            ])
            assert [(phase["generation"], phase["phase"]) for phase in case["phases"]] == [
                (generation, phase) for generation in range(1, 4) for phase in phases
            ]
            for phase in case["phases"]:
                if phase["phase"] == "before_replace":
                    assert phase["temporary"]["raw_sddl"]
                    after = next(item for item in case["phases"]
                                 if item["generation"] == phase["generation"] and
                                 item["phase"] == "after_replace")
                    assert phase["destination"]["normalized_sddl"] == after["destination"]["normalized_sddl"]
                if phase["phase"] == "after_prepare":
                    assert phase["temporary_length"] == 0
                    assert phase["temporary"]["owner_sid"] == owner_sid
                if phase["phase"] == "after_seal":
                    assert phase["temporary_length"] > 0
                if phase["phase"] == "before_publish":
                    after = next(item for item in case["phases"]
                                 if item["generation"] == phase["generation"] and
                                 item["phase"] == "after_publish")
                    assert phase["temporary"]["expected_writer_sddl"] == after["destination"]["normalized_sddl"]
                    assert after["session"]["state"] == "published"
    controls = diagnostic["cases"][1:]
    assert [generation["after"]["normalized_sddl"] for generation in controls[0]["generations"]] == [
        generation["after"]["normalized_sddl"] for generation in controls[1]["generations"]
    ], "Instrumented and uninstrumented writer outcomes differ"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("fault", ("argument", "sequence"))
def test_powershell_acl_instrumentation_rejects_changed_writer_operations(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    monkeypatch.setenv("UACP_TEST_TRACE_FAULT", fault)
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, POWERSHELL_ACL_LIFECYCLE,
        script_file=tmp_path / "lifecycle-helper.ps1",
    )
    assert result.returncode != 0
    assert "Instrumentation changed writer operations" in result.stdout + result.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("failure", ("preexisting", "cleanup"))
def test_powershell_acl_lifecycle_retains_failures_and_respects_owned_paths(
    powershell_runtime: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    monkeypatch.setenv("UACP_TEST_ACL_LAYOUT", "protected_file")
    monkeypatch.setenv("UACP_TEST_ACL_SID", "S-1-5-21-123456789-234567890-345678901-424242")
    directory = tmp_path / "direct_replace"
    sentinel = directory / "unrelated.txt"
    if failure == "preexisting":
        directory.mkdir()
        sentinel.write_text("preserve", encoding="utf-8")
    else:
        monkeypatch.setenv("UACP_TEST_CLEANUP_FAULT", "direct_replace")
    try:
        result = run_powershell_helpers(
            powershell_runtime, tmp_path, POWERSHELL_ACL_LIFECYCLE,
            script_file=tmp_path / "lifecycle-helper.ps1",
        )
        assert result.returncode != 0
        records = [line.removeprefix("UACP_ACL_LIFECYCLE=") for line in result.stdout.splitlines()
                   if line.startswith("UACP_ACL_LIFECYCLE=")]
        assert len(records) == 1, result.stdout + result.stderr
        diagnostic = json.loads(records[0])
        case = diagnostic["cases"][0]
        assert directory.exists()
        assert not case["cleanup"]["removed"]
        if failure == "preexisting":
            assert sentinel.read_text(encoding="utf-8") == "preserve"
            assert not case["owned"] and not case["cleanup"]["attempted"]
            assert "Refusing a pre-existing case directory" in case["errors"][0]["message"]
        else:
            assert case["owned"] and case["cleanup"]["attempted"]
            assert case["cleanup"]["error"] == "Injected owned-directory cleanup failure"
            assert case["persistence"] is not None
        assert all(item["cleanup"]["removed"] for item in diagnostic["cases"][1:])
    finally:
        if directory.exists():
            shutil.rmtree(directory)


@pytest.mark.parametrize("change", ("owner", "group", "dacl-mask", "dacl-protection"))
def test_powershell_acl_diagnostics_survive_rejected_comparison_changes(
    powershell_runtime: str, tmp_path: Path, change: str,
) -> None:
    mutations = {
        "owner": "$after.Owner = [System.Security.Principal.SecurityIdentifier]'S-1-0-0'",
        "group": "$after.Group = [System.Security.Principal.SecurityIdentifier]'S-1-0-0'",
        "dacl-mask": "$after.DiscretionaryAcl[0].AccessMask = $after.DiscretionaryAcl[0].AccessMask -bxor 1",
        "dacl-protection": (
            "$after.SetFlags($after.ControlFlags -bxor "
            "[System.Security.AccessControl.ControlFlags]::DiscretionaryAclProtected)"
        ),
    }
    command = POWERSHELL_REPLACEMENTS.replace(
        "evidence_class = 'local_helper'", f"evidence_class = 'synthetic_comparison_fault'; injected_change = '{change}'",
    ).replace(
        "# Synthetic comparison fault, when requested by a regression; captured descriptors remain actual.",
        mutations[change],
    )
    result = run_powershell_helpers(powershell_runtime, tmp_path, command)
    diagnostic = replacement_diagnostics(result)
    assert result.returncode != 0
    assert "Replacement changed existing permissions at generation 1" in result.stdout + result.stderr
    assert diagnostic["evidence_class"] == "synthetic_comparison_fault"
    assert diagnostic["injected_change"] == change
    assert [snapshot["generation"] for snapshot in diagnostic["snapshots"]] == [0, 1, 2, 3]
    assert diagnostic["capture_errors"] == []


def test_powershell_actual_json_writer_preserves_locked_destination_and_removes_temporary(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(powershell_runtime, tmp_path, r"""
$path = Join-Path $EvidenceRoot 'locked journal.json'
Write-UacpJson -Path $path -Value @{ unchanged = $true }
$lock = [System.IO.File]::Open($path, [System.IO.FileMode]::Open,
    [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
$failure = $null
try { Write-UacpJson -Path $path -Value @{ unchanged = $false } }
catch { $failure = $_ }
finally { $lock.Dispose() }
if ($null -eq $failure) { throw 'Locked replacement unexpectedly succeeded' }
if ($failure.Exception.Message -notmatch 'publication_state=not_published' -or
    $failure.Exception.Data['UacpPublicationState'] -ne 'not_published' -or
    $failure.Exception.Data['UacpPublicationApiSucceeded'] -ne $false -or
    $null -eq $failure.Exception.InnerException) {
    throw 'Writer failure did not retain explicit publication state and its original cause'
}
if (@(Get-ChildItem -LiteralPath $EvidenceRoot -Filter '*.tmp').Count) { throw 'Failed write left temporary files' }
""")
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((tmp_path / "locked journal.json").read_text()) == {"unchanged": True}


@pytest.mark.parametrize("failed_file", ("none", "creation-journal.json", "cleanup.json", "observations.json"))
def test_powershell_finalization_independently_retains_evidence_and_preserves_outcomes(
    powershell_runtime: str, contract_fixture: tuple[dict, Path], failed_file: str,
) -> None:
    raw, root = contract_fixture
    (root / "initial.json").write_text(json.dumps(raw), encoding="utf-8")
    result = run_powershell_helpers(powershell_runtime, root, r"""
$initial = Get-Content -LiteralPath (Join-Path $EvidenceRoot 'initial.json') -Raw | ConvertFrom-Json
$Script:Rows = @{}
foreach ($row in $initial.assertions) { $Script:Rows[$row.id] = $row }
$Script:Identities = @{}
foreach ($property in $initial.identities.PSObject.Properties) { $Script:Identities[$property.Name] = $property.Value }
$Script:Journal = @{ roots = @(); users = @(); services = @(); errors = @() }
if ('FAILED_FILE' -ne 'none') { $Script:Journal.errors += 'Original coordinator failure' }
$Script:SourceContract = @{
    historical_baseline = $Script:HistoricalBaseline
    approved_source_revision = $Script:ApprovedSourceRevision
    checked_out_sha = $initial.sha
    source_guard = 'pass'
    working_tree_source_diff = @()
    committed_source_diff = @()
    untracked_source_files = @()
    working_tree_matches_approved_revision = $true
    committed_checkout_matches_approved_revision = $true
    installed_source_matches_approved_revision = $true
}
$Script:ProductionPassed = $true
$Script:ForcedTermination = $false
$FixtureResult = 'success'
$cleanup = @{ services = @(); processes = @(); resources = @(); errors = @();
    service_errors = @(); process_errors = @(); resource_errors = @() }
$Script:Attempts = @()
function Write-UacpJson {
    [CmdletBinding(SupportsShouldProcess)]
    param([string]$Path, [object]$Value)
    $name = [System.IO.Path]::GetFileName($Path)
    $Script:Attempts += $name
    if ($name -eq 'FAILED_FILE') { throw "Injected $name retention failure" }
    $json = $Value | ConvertTo-Json -Depth 30 -Compress
    [System.IO.File]::WriteAllText($Path, $json, (New-Object System.Text.UTF8Encoding($false)))
}
Save-UacpFinalEvidence -Cleanup $cleanup -EvidenceRoot $EvidenceRoot -ReviewedSha $initial.sha
@{ attempts = $Script:Attempts; journal_errors = $Script:Journal.errors; cleanup_errors = $cleanup.errors } |
    ConvertTo-Json -Depth 10 |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'test-receipt.json') -Encoding UTF8
$exitGuard = $ast.EndBlock.Statements[-1]
if ($exitGuard -isnot [System.Management.Automation.Language.IfStatementAst]) { throw 'Actual exit guard missing' }
& ([scriptblock]::Create($exitGuard.Extent.Text))
""".replace("FAILED_FILE", failed_file), finalization=True)
    assert (root / "test-receipt.json").exists(), result.stdout + result.stderr
    receipt = json.loads((root / "test-receipt.json").read_text(encoding="utf-8-sig"))
    assert receipt["attempts"] == ["creation-journal.json", "cleanup.json", "observations.json"]
    if failed_file == "none":
        assert result.returncode == 0, result.stdout + result.stderr
        assert receipt["journal_errors"] == receipt["cleanup_errors"] == []
        retained = json.loads((root / "observations.json").read_text())
        assert assertions.validate_report(retained, root, SHA)["eligible_for_acceptance"]
        return
    assert result.returncode == 1, result.stdout + result.stderr
    assert receipt["journal_errors"][0] == "Original coordinator failure"
    assert any(f"Injected {failed_file} retention failure" in error for error in receipt["journal_errors"])
    assert any(f"Injected {failed_file} retention failure" in error for error in receipt["cleanup_errors"])
    assert not (root / failed_file).exists()
    for name in ("creation-journal.json", "cleanup.json", "observations.json"):
        if name != failed_file:
            json.loads((root / name).read_text())
    if failed_file != "observations.json":
        retained = json.loads((root / "observations.json").read_text())
        assert retained["journal_errors"][0] == "Original coordinator failure"
        assert any(f"Injected {failed_file} retention failure" in error for error in retained["journal_errors"])
        assert not assertions.validate_report(retained, root, SHA)["eligible_for_acceptance"]
        if failed_file == "cleanup.json":
            cleanup_rows = [row for row in retained["assertions"] if row["host"] == "cleanup"]
            assert len(cleanup_rows) == 3
            assert all(row["outcome"] == "fail" and row["evidence"] == [] for row in cleanup_rows)


@pytest.mark.parametrize("connect_error,read_error", (
    (535, None), (997, None),
    (997, "Named-pipe operation exceeded its deadline"), (997, "Named-pipe operation wait failed"),
))
def test_fake_endpoint_connection_race_collects_only_issued_io(
    monkeypatch: pytest.MonkeyPatch, connect_error: int, read_error: str | None,
) -> None:
    class NativeError(Exception):
        def __init__(self, code: int) -> None:
            self.winerror = code

    handle = SimpleNamespace(Close=lambda: None)
    collected: list[int] = []
    setup = {
        "phase": "fake_endpoint_owned_query_setup",
        "status": "passed",
        "intended_sid": "S-1-5-21-1",
        "observed_sid": "S-1-5-21-1",
        "consumer_sid": "S-1-5-21-2",
        "cleanup_errors": [],
    }

    def connect(*arguments: Any) -> None:
        raise NativeError(connect_error)

    def finish(*arguments: Any) -> None:
        assert connect_error == 997, "Already-connected pipe has no pending connect operation"
        collected.append(connect_error)

    def read(*arguments: Any) -> bytes:
        if read_error:
            raise probe.AuthorityError(read_error)
        raise NativeError(109)

    native = SimpleNamespace(
        current_sid=lambda: "S-1-5-21-1", pipe_descriptor=lambda *args: None,
        pipe=SimpleNamespace(CreateNamedPipe=lambda *args: handle, ConnectNamedPipe=connect),
        types=SimpleNamespace(error=NativeError, OVERLAPPED=SimpleNamespace),
        event=SimpleNamespace(OpenEvent=lambda *args: handle, CreateEvent=lambda *args: handle,
                              SetEvent=lambda *args: None, WaitForSingleObject=lambda *args: 0),
        finish_io=finish, read=read,
        _begin_io=lambda: None,
        _end_io=lambda: None,
        release_io_event=lambda _handle, connection: connection.hEvent.Close(),
        release_io_handle=lambda owned: owned.Close(),
    )
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(probe, "_prepare_owned_fake_query_security", lambda *args: setup)
    plan = {
        "server_sid": "S-1-5-21-1",
        "client_sid": "S-1-5-21-2",
        "ready": "ready",
        "stop": "stop",
    }
    if read_error:
        with pytest.raises(probe.AuthorityError, match=read_error):
            probe.fake_server(plan)
        return
    result = probe.fake_server(plan)
    assert result == {
        "candidate_bytes_received": 0,
        "passed": True,
        "security": setup,
    }
    assert collected == ([997] if connect_error == 997 else [])


def _owned_fake_security_native(
    consumer_sid: str = "S-1-5-21-2",
) -> tuple[SimpleNamespace, Mock, Mock]:
    process = Mock(name="process")
    token = Mock(name="token")
    process_dacl = Mock(name="process_dacl")
    token_dacl = Mock(name="token_dacl")
    process_before = {"owner_sid": "server", "group_sid": "server", "aces": []}
    process_after = {
        "owner_sid": "server",
        "group_sid": "server",
        "aces": [{"type": 0, "flags": 0, "mask": 0x1000, "sid": consumer_sid}],
    }
    token_before = {"owner_sid": "server", "group_sid": "server", "aces": []}
    token_after = {
        "owner_sid": "server",
        "group_sid": "server",
        "aces": [{"type": 0, "flags": 0, "mask": 0x8, "sid": consumer_sid}],
    }
    native = SimpleNamespace(
        current_sid=Mock(return_value="S-1-5-21-1"),
        api=SimpleNamespace(OpenProcess=Mock(return_value=process)),
        security=SimpleNamespace(
            OpenProcessToken=Mock(return_value=token),
            SetSecurityInfo=Mock(),
        ),
        _kernel_descriptor_snapshot=Mock(side_effect=[
            (process_before, process_dacl),
            (process_after, process_dacl),
            (token_before, token_dacl),
            (token_after, token_dacl),
        ]),
        _ensure_query_dacl=Mock(side_effect=[[consumer_sid], [consumer_sid]]),
        _validate_descriptor_preservation=Mock(),
        _validate_query_dacl=Mock(),
    )
    return native, process, token


def test_fake_endpoint_owns_exact_process_and_token_query_setup() -> None:
    native, process, token = _owned_fake_security_native()

    evidence = probe._prepare_owned_fake_query_security(
        native, "S-1-5-21-1", "S-1-5-21-2",
    )

    assert evidence["status"] == "passed"
    assert evidence["process"]["requested_access"] == "0x61000"
    assert evidence["process"]["granted_access"] == "0x1000"
    assert evidence["token"]["requested_access"] == "0x60008"
    assert evidence["token"]["granted_access"] == "0x8"
    assert evidence["cleanup_errors"] == []
    native.api.OpenProcess.assert_called_once_with(0x61000, False, os.getpid())
    native.security.OpenProcessToken.assert_called_once_with(process, 0x60008)
    assert native.security.SetSecurityInfo.call_count == 2
    assert native._ensure_query_dacl.call_args_list[0].args[2:] == (
        0x1000, "Fake endpoint process",
    )
    assert native._ensure_query_dacl.call_args_list[1].args[2:] == (
        0x8, "Fake endpoint token",
    )
    process.Close.assert_called_once_with()
    token.Close.assert_called_once_with()
    assert evidence["process"]["handle_close_succeeded"] is True
    assert evidence["token"]["handle_close_succeeded"] is True


def test_fake_endpoint_rejects_incorrect_identity_before_query_setup() -> None:
    native, _, _ = _owned_fake_security_native()
    native.current_sid.return_value = "S-1-5-21-9"

    with pytest.raises(probe.FakeEndpointSetupError, match="identity mismatch") as caught:
        probe._prepare_owned_fake_query_security(
            native, "S-1-5-21-1", "S-1-5-21-2",
        )

    native.api.OpenProcess.assert_not_called()
    assert caught.value.evidence["status"] == "failed"
    assert caught.value.evidence["observed_sid"] == "S-1-5-21-9"


@pytest.mark.parametrize("failure", ("descriptor", "excessive"))
def test_fake_endpoint_setup_failure_preserves_exact_error_and_cleanup(failure: str) -> None:
    native, process, token = _owned_fake_security_native()
    if failure == "descriptor":
        native._kernel_descriptor_snapshot.side_effect = OSError("descriptor observation failed")
    else:
        native._validate_query_dacl.side_effect = [
            None,
            probe.AuthorityError(
                "Fake endpoint token DACL grants broader or different rights "
                "to protected client S-1-5-21-2"
            ),
        ]

    with pytest.raises(probe.FakeEndpointSetupError) as caught:
        probe._prepare_owned_fake_query_security(
            native, "S-1-5-21-1", "S-1-5-21-2",
        )

    assert caught.value.__cause__ is not None
    assert caught.value.evidence["status"] == "failed"
    assert caught.value.evidence["error"] in str(caught.value)
    assert caught.value.evidence["cleanup_errors"] == []
    process.Close.assert_called_once_with()
    if failure == "descriptor":
        token.Close.assert_not_called()
    else:
        token.Close.assert_called_once_with()


def test_fake_endpoint_preserves_original_setup_error_and_close_failure() -> None:
    class NativeError(Exception):
        winerror = 5

    native, process, _ = _owned_fake_security_native()
    setup_error = NativeError("OpenProcessToken owned token")
    close_error = OSError("process close failed")
    native.security.OpenProcessToken.side_effect = setup_error
    process.Close.side_effect = close_error

    with pytest.raises(probe.FakeEndpointSetupError, match="OpenProcessToken owned token") as caught:
        probe._prepare_owned_fake_query_security(
            native, "S-1-5-21-1", "S-1-5-21-2",
        )

    assert caught.value.__cause__ is setup_error
    assert caught.value.evidence["winerror"] == 5
    assert caught.value.evidence["error"] == "OpenProcessToken owned token"
    assert caught.value.evidence["cleanup_errors"] == [
        "process handle close failed: process close failed"
    ]
    assert caught.value.evidence["process"]["handle_close_succeeded"] is False


def test_fake_endpoint_signals_readiness_only_after_owned_security_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NativeError(Exception):
        def __init__(self, code: int) -> None:
            self.winerror = code

    events: list[str] = []
    pipe = SimpleNamespace(Close=lambda: events.append("pipe-close"))
    ready = SimpleNamespace(Close=lambda: events.append("ready-close"))
    stop = SimpleNamespace(Close=lambda: events.append("stop-close"))
    connection_event = SimpleNamespace(Close=lambda: events.append("event-close"))
    connection = SimpleNamespace(hEvent=connection_event)
    setup = {
        "phase": "fake_endpoint_owned_query_setup",
        "status": "passed",
        "intended_sid": "S-1-5-21-1",
        "observed_sid": "S-1-5-21-1",
        "consumer_sid": "S-1-5-21-2",
        "cleanup_errors": [],
    }

    def prepare(*args: Any) -> dict[str, Any]:
        events.append("owned-security-readback")
        return setup

    native = SimpleNamespace(
        pipe_descriptor=lambda *args: events.append("pipe-descriptor") or object(),
        pipe=SimpleNamespace(
            CreateNamedPipe=lambda *args: events.append("pipe-created") or pipe,
            ConnectNamedPipe=lambda *args: events.append("connect-pending"),
        ),
        types=SimpleNamespace(error=NativeError, OVERLAPPED=lambda: connection),
        event=SimpleNamespace(
            OpenEvent=lambda access, inherit, name: ready if name == "ready" else stop,
            CreateEvent=lambda *args: connection_event,
            SetEvent=lambda handle: events.append("ready-signaled"),
            WaitForSingleObject=lambda *args: 0,
        ),
        finish_io=lambda *args: events.append("connect-completed"),
        read=lambda *args: (_ for _ in ()).throw(NativeError(109)),
        _begin_io=lambda: None,
        _end_io=lambda: None,
        release_io_event=lambda *args: events.append("event-release"),
        release_io_handle=lambda *args: events.append("pipe-release"),
    )
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(probe, "_prepare_owned_fake_query_security", prepare)

    result = probe.fake_server({
        "server_sid": "S-1-5-21-1",
        "client_sid": "S-1-5-21-2",
        "ready": "ready",
        "stop": "stop",
    })

    assert result["passed"] is True
    assert events[:4] == [
        "owned-security-readback",
        "pipe-descriptor",
        "pipe-created",
        "ready-signaled",
    ]
    assert setup["cleanup_errors"] == []


def test_fake_endpoint_pending_io_requires_bounded_handle_retirement() -> None:
    retirement = Mock()
    retirement.wait.return_value = False
    native = SimpleNamespace(
        release_io_event=Mock(),
        release_io_handle=Mock(return_value=retirement),
    )
    evidence = {"cleanup_errors": []}

    probe._release_fake_server_io(evidence, native, Mock(), Mock())

    retirement.wait.assert_called_once_with(
        probe.PENDING_IO_CLEANUP_SECONDS + 0.25,
    )
    assert evidence["cleanup_errors"] == [
        "pipe retirement remained incomplete after the cleanup bound",
    ]


def test_client_exchange_reports_handle_retirement_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NativeError(Exception):
        pass

    retirement = Mock()
    retirement.wait.return_value = False
    handle = Mock()
    native = SimpleNamespace(
        types=SimpleNamespace(error=NativeError),
        verify_server=Mock(),
        release_io_handle=Mock(return_value=retirement),
    )
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(probe, "connect", Mock(return_value=handle))
    monkeypatch.setattr(probe, "load_config", Mock(
        return_value=SimpleNamespace(authority_sid="service"),
    ))
    monkeypatch.setattr(probe, "write_frame", Mock())
    monkeypatch.setattr(probe, "read_frame", Mock(return_value=json.dumps({
        "protocol_version": 1, "ok": True, "result": {},
    }).encode()))

    result = probe.exchange("validator", {"operation": "claim"})

    assert result["stage"] == "cleanup"
    assert result["request_sent"] is True
    assert "retirement exceeded" in result["detail"]
    retirement.wait.assert_called_once_with(
        probe.PENDING_IO_CLEANUP_SECONDS + 0.25,
    )


def test_client_exchange_preserves_original_error_during_cleanup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NativeError(Exception):
        pass

    retirement = Mock()
    retirement.wait.return_value = False
    handle = Mock()
    native = SimpleNamespace(
        types=SimpleNamespace(error=NativeError),
        verify_server=Mock(),
        release_io_handle=Mock(return_value=retirement),
    )
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(probe, "connect", Mock(return_value=handle))
    monkeypatch.setattr(probe, "load_config", Mock(
        return_value=SimpleNamespace(authority_sid="service"),
    ))
    monkeypatch.setattr(probe, "write_frame", Mock())
    failure = probe.AuthorityError("original response timeout")
    monkeypatch.setattr(probe, "read_frame", Mock(side_effect=failure))

    result = probe.exchange("validator", {"operation": "claim"})

    assert result["stage"] == "response"
    assert result["error"] == "AuthorityError"
    assert result["detail"] == "original response timeout"
    assert result["cleanup_error"] == "AuthorityError"
    assert "retirement exceeded" in result["cleanup_detail"]


def test_fake_endpoint_setup_failure_never_signals_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native = SimpleNamespace(
        pipe=SimpleNamespace(CreateNamedPipe=Mock()),
        event=SimpleNamespace(OpenEvent=Mock(), SetEvent=Mock()),
    )
    setup_evidence = {"status": "failed", "error": "DACL readback failed"}
    error = probe.FakeEndpointSetupError("DACL readback failed", setup_evidence)
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(
        probe, "_prepare_owned_fake_query_security", Mock(side_effect=error),
    )

    with pytest.raises(probe.FakeEndpointSetupError) as caught:
        probe.fake_server({
            "server_sid": "S-1-5-21-1",
            "client_sid": "S-1-5-21-2",
            "ready": "ready",
            "stop": "stop",
        })

    assert caught.value is error
    native.pipe.CreateNamedPipe.assert_not_called()
    native.event.OpenEvent.assert_not_called()
    native.event.SetEvent.assert_not_called()


def test_fake_endpoint_setup_failure_receipt_preserves_original_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    plan = tmp_path / "plan.json"
    output = tmp_path / "output.json"
    plan.write_text(json.dumps({"action": "fake"}), encoding="utf-8")
    evidence = {
        "status": "failed",
        "error": "DACL readback failed",
        "cleanup_errors": ["token close failed"],
    }
    setup_error = probe.FakeEndpointSetupError(
        "Fake endpoint owned query setup failed: DACL readback failed", evidence,
    )
    monkeypatch.setattr(
        probe, "INSTALL_ROOT", Path(__file__).resolve().parents[2],
    )
    monkeypatch.setattr(probe, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        probe, "_token",
        lambda: {"sid": "S-1-5-21-1", "pid": os.getpid()},
    )
    monkeypatch.setattr(probe, "perform", Mock(side_effect=setup_error))
    monkeypatch.setattr(
        sys, "argv",
        ["native_probe.py", "--plan", str(plan), "--output", str(output)],
    )

    with pytest.raises(SystemExit) as caught:
        probe.main()

    assert caught.value.code == 1
    receipt = json.loads(output.read_text(encoding="utf-8"))
    assert receipt["error"] == "FakeEndpointSetupError"
    assert receipt["detail"] == str(setup_error)
    assert receipt["fixture_evidence"] == evidence
    assert receipt["result"] == {"passed": False}


@pytest.mark.parametrize("variant,expected", (
    ("valid", True),
    ("generic-denied", False),
    ("request-sent", False),
    ("unexpected-bytes", False),
    ("wrong-identity", False),
    ("pid-mismatch", False),
    ("process-excessive", False),
    ("token-excessive", False),
    ("missing-process-readback", False),
    ("cleanup-error", False),
))
def test_p06_identity_proof_requires_exact_owned_setup_and_specific_rejection(
    powershell_runtime: str,
    tmp_path: Path,
    variant: str,
    expected: bool,
) -> None:
    command = rf"""
$consumer='S-1-5-21-1003'; $other='S-1-5-21-1004'
$processAce=[pscustomobject]@{{ type=0; flags=0; mask=0x1000; sid=$consumer }}
$tokenAce=[pscustomobject]@{{ type=0; flags=0; mask=0x8; sid=$consumer }}
$security=[pscustomobject]@{{
    phase='fake_endpoint_owned_query_setup'; status='passed';
    intended_sid=$other; observed_sid=$other; consumer_sid=$consumer;
    cleanup_errors=@();
    process=[pscustomobject]@{{
        pid=4242; requested_access='0x61000'; granted_access='0x1000';
        handle_acquired=$true; update_completed=$true; handle_close_succeeded=$true;
        dacl_after=[pscustomobject]@{{ aces=@($processAce) }}
    }};
    token=[pscustomobject]@{{
        requested_access='0x60008'; granted_access='0x8';
        handle_acquired=$true; update_completed=$true; handle_close_succeeded=$true;
        dacl_after=[pscustomobject]@{{ aces=@($tokenAce) }}
    }}
}}
$fake=@{{
    token=[pscustomobject]@{{ sid=$other; pid=4242 }};
    data=[pscustomobject]@{{
        passed=$true; candidate_bytes_received=0; security=$security
    }}
}}
$reply=[pscustomobject]@{{
    stage='server_identity'; error='AuthorityError';
    detail='Named-pipe server has an unexpected Windows identity';
    request_sent=$false
}}
switch ('{variant}') {{
    'generic-denied' {{ $reply.stage='connect'; $reply.error='OSError'; $reply.detail='Access denied'; $reply | Add-Member -NotePropertyName winerror -NotePropertyValue 5 -Force }}
    'request-sent' {{ $reply.request_sent=$true }}
    'unexpected-bytes' {{ $fake.data.candidate_bytes_received=1 }}
    'wrong-identity' {{ $security.observed_sid='S-1-5-18' }}
    'pid-mismatch' {{ $fake.token.pid=4243 }}
    'process-excessive' {{ $processAce.mask=0x1010 }}
    'token-excessive' {{ $tokenAce.mask=0x28 }}
    'missing-process-readback' {{ $security.process.dacl_after=$null }}
    'cleanup-error' {{ $security.cleanup_errors=@('pipe close failed') }}
}}
$actual=Test-UacpP06IdentityProof -ClientReply $reply -FakeResult $fake `
    -IntendedServerSid $other -ConsumerSid $consumer
Write-Output ('P06_IDENTITY_PROOF=' + ($actual | ConvertTo-Json -Compress))
if ($actual -ne ${str(expected).lower()}) {{ exit 1 }}
"""
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, command, initialize_native=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"P06_IDENTITY_PROOF={str(expected).lower()}" in result.stdout


@pytest.mark.parametrize("ready,has_error", ((True, False), (False, True)))
def test_p06_readiness_retains_original_setup_failure(
    powershell_runtime: str,
    tmp_path: Path,
    ready: bool,
    has_error: bool,
) -> None:
    receipt = tmp_path / "fake-setup.json"
    if has_error:
        receipt.write_text(json.dumps({
            "error": "FakeEndpointSetupError",
            "detail": "DACL readback denied",
            "result": {"passed": False},
            "fixture_evidence": {"status": "failed", "error": "DACL readback denied"},
        }), encoding="utf-8")
    gate_wait = str(ready).lower()
    command = rf"""
$gate=[pscustomobject]@{{}}
$gate | Add-Member -MemberType ScriptMethod -Name Wait -Value {{
    param([int]$milliseconds) return ${gate_wait}
}}
$probe=@{{ output='{receipt}' }}
$message=$null
try {{
    Wait-UacpFakeEndpointReady -Gate $gate -Probe $probe
}} catch {{
    $message=$_.Exception.Message
}}
Write-Output ('P06_READINESS=' + ([pscustomobject]@{{ message=$message }} | ConvertTo-Json -Compress))
if (${gate_wait}) {{
    if ($null -ne $message) {{ exit 2 }}
}} elseif ($message -notlike '*DACL readback denied*') {{
    exit 3
}}
"""
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, command, initialize_native=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    if has_error:
        assert "DACL readback denied" in result.stdout
    else:
        assert '"message":null' in result.stdout


def test_p06_setup_failure_preserves_completed_assertions_and_blocks_dependents(
    powershell_runtime: str,
    tmp_path: Path,
) -> None:
    command = r"""
$rows=@{
    p03=@{ outcome='pass'; evidence=@('retained') };
    p06=@{ outcome='not executed'; evidence=@() };
    restart=@{ outcome='not executed'; evidence=@() };
    controlled=@{ outcome='not executed'; evidence=@() }
}
Resolve-UacpFailureAttribution -Rows $rows -ActiveAssertion 'p06' `
    -Message 'Fake endpoint setup failed before readiness: DACL readback denied' -Authorized $true
Write-Output ('P06_ATTRIBUTION=' + ([pscustomobject]@{
    p03=$rows.p03.outcome; p06=$rows.p06.outcome;
    restart=$rows.restart.outcome; controlled=$rows.controlled.outcome
} | ConvertTo-Json -Compress))
if ($rows.p03.outcome -ne 'pass' -or $rows.p06.outcome -ne 'fail' -or
    $rows.restart.outcome -ne 'blocked' -or $rows.controlled.outcome -ne 'blocked') {
    exit 1
}
"""
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, command, initialize_native=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"p03":"pass"' in result.stdout
    assert '"p06":"fail"' in result.stdout
    assert '"restart":"blocked"' in result.stdout


@pytest.mark.parametrize("detail,expected", (
    ("Named-pipe server has an unexpected Windows identity", True),
    ("Windows security/IPC operation failed (5)", False),
    ("Named-pipe operation wait failed", False),
))
def test_server_identity_refusal_requires_specific_authentication_result(detail: str, expected: bool) -> None:
    assert probe.refused({"stage": "server_identity", "error": "AuthorityError",
                          "detail": detail, "request_sent": False}) is expected


def test_pinned_source_inventory_matches_installed_package_snapshot() -> None:
    root = Path(__file__).resolve().parents[2]
    resolved_revision = resolve_pinned_source_revision(root)
    prefix = "src/universal_agent_control_plane/"
    names = subprocess.check_output(
        ["git", "-C", str(root), "ls-tree", "-r", "--name-only",
         resolved_revision, "--", prefix],
        text=True,
    ).splitlines()
    approved = {}
    for name in names:
        if name.startswith(prefix) and name.endswith(".py"):
            key = name[len(prefix):].replace("\\", "/")
            content = subprocess.check_output(
                ["git", "-C", str(root), "show", f"{resolved_revision}:{name}"],
            )
            approved[key] = hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()

    installed = probe.package_source_inventory()
    assert assertions.canonical_source_inventory(installed) == assertions.canonical_source_inventory(approved)
    assert len(installed) == 24

    changed = dict(approved)
    changed[next(iter(changed))] = "0" * 64
    assert assertions.canonical_source_inventory(changed) != assertions.canonical_source_inventory(approved)
    removed = dict(approved)
    removed.pop(next(iter(removed)))
    assert assertions.canonical_source_inventory(removed) != assertions.canonical_source_inventory(approved)
    newly_added = dict(approved)
    newly_added["unexpected.py"] = "1" * 64
    assert assertions.canonical_source_inventory(newly_added) != assertions.canonical_source_inventory(approved)


def test_package_inventory_succeeds_with_windows_imports_explicitly_refused(
    tmp_path: Path,
) -> None:
    probe_path = Path(__file__).resolve().parents[0] / "native_probe.py"
    blocker = tmp_path / "blocked_imports"
    blocker.mkdir()
    source = """
import builtins
import hashlib
import json
from pathlib import Path

real_import = builtins.__import__
native_names = {'win32security', 'win32file', 'servicemanager', 'pywintypes'}
def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name in native_names or name.startswith(('win32', 'pywin')):
        raise ImportError('Windows-only import refused: ' + name)
    return real_import(name, globals, locals, fromlist, level)
builtins.__import__ = guarded_import

namespace = {}
probe_text = Path(r'''PROBE_PATH''').read_text(encoding='utf-8')
exec(compile(probe_text, r'''PROBE_PATH''', 'exec'), namespace)
inventory = namespace['package_source_inventory']()
if not inventory or any(chr(92) in key for key in inventory):
    raise RuntimeError('Cross-platform inventory collection failed')
print(json.dumps({'count': len(inventory), 'keys': sorted(inventory)}, sort_keys=True))
""".replace("PROBE_PATH", str(probe_path).replace("\\", "\\\\").replace("'", "''"))
    result = subprocess.run(
        [sys.executable, "-c", source],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["count"] == 24
    assert all(key.endswith(".py") and chr(92) not in key for key in receipt["keys"])


def test_pinned_source_resolver_rejects_unknown_remote() -> None:
    with pytest.raises(RuntimeError, match="origin"):
        resolve_pinned_source_revision(Path("."), remote="caller-supplied")


def test_pinned_source_resolver_shallow_fixture_uses_exact_fetch_not_parent() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    start = source.rfind("def test_pinned_source_resolver_shallow_local_remote_positive")
    end = source.index("def test_pinned_source_resolver_shallow_local_remote_negative", start)
    fixture = source[start:end]
    assert "APPROVED_SOURCE_REVISION}^" not in fixture
    assert '"fetch"' in fixture
    assert '"--no-tags"' in fixture
    assert '"source"' in fixture
    assert "APPROVED_SOURCE_REVISION" in fixture


def test_pinned_source_resolver_shallow_local_remote_positive(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    resolved = resolve_pinned_source_revision(root)
    remote = tmp_path / "approved.git"
    subprocess.run(
        ["git", "-C", str(root), "clone", "--bare", ".", str(remote)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    subprocess.run(
        ["git", "--git-dir", str(remote), "remote", "add", "source", str(root)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    subprocess.run(
        ["git", "--git-dir", str(remote), "fetch", "--no-tags", "source",
         APPROVED_SOURCE_REVISION],
        capture_output=True, text=True, timeout=30, check=True,
    )
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "--depth=1", remote.as_uri(), str(shallow)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    missing = subprocess.run(
        ["git", "-C", str(shallow), "cat-file", "-t", APPROVED_SOURCE_REVISION],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert missing.returncode != 0
    assert resolve_pinned_source_revision(shallow) == resolved


def test_pinned_source_resolver_shallow_local_remote_negative(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "-C", str(work), "init"], capture_output=True, text=True, timeout=30, check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "UACP Test"], capture_output=True, text=True, timeout=30, check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "uacp@example.invalid"], capture_output=True, text=True, timeout=30, check=True)
    (work / "tracked.txt").write_text("local-only", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "tracked.txt"], capture_output=True, text=True, timeout=30, check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "local-only"], capture_output=True, text=True, timeout=30, check=True)
    remote = tmp_path / "local-only.git"
    subprocess.run(["git", "-C", str(work), "clone", "--bare", ".", str(remote)], capture_output=True, text=True, timeout=30, check=True)
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "--depth=1", remote.as_uri(), str(shallow)], capture_output=True, text=True, timeout=30, check=True)
    with pytest.raises(RuntimeError, match="Pinned commit fetch failed|remains unresolved"):
        resolve_pinned_source_revision(shallow)


def test_pinned_source_resolver_timeout_is_explicit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def timeout(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd="git", timeout=kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="inspection failed"):
        resolve_pinned_source_revision(tmp_path)


@pytest.fixture
def contract_fixture(tmp_path: Path) -> tuple[dict, Path]:
    # Synthetic contract data only: no identity, service or native evidence is established by these tests.
    source_contract = {
        "historical_baseline": assertions.BASELINE,
        "approved_source_revision": assertions.APPROVED_SOURCE,
        "checked_out_sha": SHA,
        "source_guard": "pass",
        "working_tree_source_diff": [],
        "committed_source_diff": [],
        "untracked_source_files": [],
        "working_tree_matches_approved_revision": True,
        "committed_checkout_matches_approved_revision": True,
        "installed_source_matches_approved_revision": True,
    }
    source_inventory = {"__init__.py": "a" * 64, "runners/greeting.py": "b" * 64}
    proof_files = {
        "proof.json": {"fixture": True},
        "P01-source.json": {"files": source_inventory, "fixture": True},
        "P01-source_contract.json": source_contract,
        "P01-deployment.json": {"approved_source": source_inventory},
    }
    for name, value in proof_files.items():
        (tmp_path / name).write_text(json.dumps(value), encoding="utf-8")
    digest = {
        name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
        for name in proof_files
    }
    identities = {role: f"S-1-5-21-{index}" for index, role in enumerate(
        ("authority", "validator", "consumer", "other", "reviewer", "reviewer_other",
         "unconfigured", "coordinator"), 1)}
    rows = []
    for spec in assertions.catalog():
        evidence = []
        for kind in spec.required_evidence:
            if spec.id == "P01-install" and kind == "source":
                name = "P01-source.json"
            elif spec.id == "P01-install" and kind == "source_contract":
                name = "P01-source_contract.json"
            elif spec.id == "P01-install" and kind == "deployment":
                name = "P01-deployment.json"
            else:
                name = "proof.json"
            evidence.append({"kind": kind, "path": name, "sha256": digest[name]})
        rows.append({"id": spec.id, "host": spec.host, "expected_result": spec.expected_result,
                     "expected_sid": identities[spec.role], "observed_sid": identities[spec.role],
                     "outcome": "pass", "evidence": evidence})
    return {"sha": SHA, "baseline": assertions.BASELINE,
            "approved_source_revision": assertions.APPROVED_SOURCE, "tested_checkout_sha": SHA,
            "source_contract": source_contract, "execution_kind": "native",
            "fixture_result": "success", "production_checkpoint_passed": True,
            "identities": identities, "assertions": rows}, tmp_path


def test_complete_contract_fixture_is_eligible_not_native_attestation(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    assert assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("outcome", ("blocked", "not executed"))
def test_unexecuted_assertions_remain_distinct_and_ineligible(
    contract_fixture: tuple[dict, Path], outcome: str,
) -> None:
    raw, root = contract_fixture
    row = next(item for item in raw["assertions"] if item["id"] == "P03-consumer")
    row.update(outcome=outcome, expected_sid="", observed_sid="", evidence=[])
    report = assertions.validate_report(raw, root, SHA)
    result = next(item for item in report["assertions"] if item["id"] == row["id"])
    assert result["outcome"] == outcome
    assert result["problems"] == []
    assert not report["eligible_for_acceptance"]
    with pytest.raises(ValueError, match="All assertions"):
        assertions.result_index(report, SHA, "success", {}, {})

    row["outcome"] = "pass"
    forged = assertions.validate_report(raw, root, SHA)
    assert not forged["eligible_for_acceptance"]
    assert next(item for item in forged["assertions"] if item["id"] == row["id"])["outcome"] == "fail"


@pytest.mark.parametrize("mutation", ("partial-identity", "malformed-evidence", "wrong-host"))
def test_unexecuted_assertions_cannot_hide_malformed_evidence(
    contract_fixture: tuple[dict, Path], mutation: str,
) -> None:
    raw, root = contract_fixture
    row = next(item for item in raw["assertions"] if item["id"] == "P03-consumer")
    row.update(outcome="blocked", expected_sid="", observed_sid="", evidence=[])
    if mutation == "partial-identity":
        row["observed_sid"] = raw["identities"]["consumer"]
    elif mutation == "malformed-evidence":
        row["evidence"] = [{"kind": "token"}]
    else:
        row["host"] = "production"
    report = assertions.validate_report(raw, root, SHA)
    result = next(item for item in report["assertions"] if item["id"] == row["id"])
    assert result["outcome"] == "fail"
    assert result["problems"]
    assert not report["eligible_for_acceptance"]


def test_p01_install_evidence_survives_later_process_token_setup_failure(
    contract_fixture: tuple[dict, Path],
) -> None:
    raw, root = contract_fixture
    raw["setup_diagnostic"] = {
        "phase": "authority_service_owned_query_setup",
        "process_requested_access": "0x61000",
        "process_open_succeeded": True,
        "process_dacl_update_completed": False,
        "token_requested_access": "0x60008",
        "token_open_completed": False,
        "token_open_winerror": 5,
        "process_handle_acquired": True,
        "process_handle_close_attempted": True,
        "process_handle_close_succeeded": True,
        "token_handle_acquired": False,
        "token_handle_close_attempted": False,
        "token_handle_close_succeeded": True,
        "original_error": "OpenProcessToken query ACL",
        "diagnostic_evidence_error": None,
        "service_setup_evidence": {
            "status": "failed",
            "error": "OpenProcessToken query ACL",
        },
    }
    raw["journal_errors"] = ["OpenProcessToken query ACL; winerror=5"]
    raw["production_checkpoint_passed"] = False
    report = assertions.validate_report(raw, root, SHA)
    p01 = next(row for row in report["assertions"] if row["id"] == "P01-install")
    assert p01["outcome"] == "pass"
    assert not report["eligible_for_acceptance"]
    assert report["setup_diagnostic"]["phase"] == "authority_service_owned_query_setup"
    assert report["setup_diagnostic"]["process_dacl_update_completed"] is False
    assert report["setup_diagnostic"]["service_setup_evidence"]["status"] == "failed"
    assert report["setup_diagnostic"]["token_open_completed"] is False


@pytest.mark.parametrize("phase", ("missing", "process-open", "process-dacl", "token-open",
                                  "token-dacl", "diagnostic-retention"))
def test_process_token_setup_diagnostic_failures_remain_blocked(
    contract_fixture: tuple[dict, Path], phase: str,
) -> None:
    raw, root = contract_fixture
    raw["journal_errors"] = [f"Native setup phase: {phase}; original setup error preserved"]
    raw["production_checkpoint_passed"] = False
    raw["setup_diagnostic"] = {
        "phase": "authority_service_owned_query_setup",
        "process_requested_access": "0x61000",
        "process_open_succeeded": phase not in {"missing", "process-open"},
        "process_open_winerror": 5 if phase == "process-open" else 0,
        "process_dacl_update_completed": phase not in {"missing", "process-open", "process-dacl"},
        "process_dacl_update_winerror": 5 if phase == "process-dacl" else 0,
        "token_requested_access": "0x60008",
        "token_open_completed": phase not in {"missing", "process-open", "process-dacl", "token-open"},
        "token_open_winerror": 5 if phase == "token-open" else 0,
        "token_dacl_update_completed": phase not in {"missing", "process-open", "process-dacl", "token-open", "token-dacl"},
        "process_handle_acquired": phase not in {"missing", "process-open"},
        "process_handle_close_attempted": phase not in {"missing", "process-open"},
        "process_handle_close_succeeded": phase not in {"missing", "process-open"},
        "token_handle_acquired": phase not in {"missing", "process-open", "process-dacl", "token-open"},
        "token_handle_close_attempted": phase not in {"missing", "process-open", "process-dacl", "token-open"},
        "token_handle_close_succeeded": phase not in {"missing", "process-open", "process-dacl", "token-open"},
        "original_error": "OpenProcessToken query ACL",
        "diagnostic_evidence_error": "retention failed" if phase == "diagnostic-retention" else None,
    }
    report = assertions.validate_report(raw, root, SHA)
    p01 = next(row for row in report["assertions"] if row["id"] == "P01-install")
    assert p01["outcome"] == "pass"
    assert not report["eligible_for_acceptance"]


def test_startup_evidence_wait_is_bounded_pid_bound_and_stale_rejecting() -> None:
    coordinator = (
        Path(__file__).resolve().parents[2] / "scripts" /
        "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    ).read_text(encoding="utf-8")
    assert "function Wait-UacpStartupQueryEvidence" in coordinator
    assert "AuthorityPid" in coordinator
    assert "authority_pid" in coordinator
    assert "TimeoutSeconds" in coordinator
    assert "PID changed" in coordinator or "PID does not match" in coordinator
    assert "stopped before startup evidence" in coordinator
    assert "did not become ready within timeout" in coordinator
    assert "Get-UacpObjectProperty" in coordinator
    assert "$serviceEvidence.status" not in coordinator
    assert "$serviceEvidence.winerror" not in coordinator
    assert "$serviceEvidence.error" not in coordinator
    assert "$serviceEvidencePath = Join-Path $Script:StateRoot 'authority-query-setup.json'" in coordinator
    assert "Remove-Item -LiteralPath $serviceEvidencePath -Force -ErrorAction Stop" in coordinator


def test_native_probe_reports_privilege_enabled_state_without_changing_it() -> None:
    probe = (Path(__file__).resolve().parents[0] / "native_probe.py").read_text(encoding="utf-8")
    assert '"enabled": bool(attributes & 0x2)' in probe
    assert '"privilege_states": privilege_states' in probe


class _ClientAccessNativeError(Exception):
    def __init__(self, winerror: int, message: str = "fixture native error") -> None:
        super().__init__(message)
        self.winerror = winerror


def _client_access_native(wait_side_effect: Any, open_side_effect: Any) -> SimpleNamespace:
    native = SimpleNamespace()
    native.types = SimpleNamespace(error=_ClientAccessNativeError)
    native.current_sid = Mock(return_value="S-1-5-21-1003")
    native.pipe = Mock()
    native.pipe.WaitNamedPipe.side_effect = wait_side_effect
    native.file = Mock()
    if isinstance(open_side_effect, list) or isinstance(open_side_effect, BaseException):
        native.file.CreateFile.side_effect = open_side_effect
    else:
        native.file.CreateFile.return_value = open_side_effect
    return native


def test_client_access_matrix_uses_exact_masks_and_closes_without_writes() -> None:
    handles = [Mock() for _ in probe.CLIENT_ACCESS_DIAGNOSTIC_MASKS]
    native = _client_access_native([True] * 8, handles)

    result = probe.client_access_matrix(native, "S-1-5-21-1003")

    assert result["masks"] == [0x1, 0x2, 0x3, 0x100003]
    assert result["identity_matches"] is True
    assert result["sequence_valid"] is True
    assert result["invalidated_reason"] is None
    assert result["bytes_sent"] == 0
    assert len(result["attempts"]) == 4
    assert native.file.CreateFile.call_count == 4
    assert native.pipe.WaitNamedPipe.call_count == 8
    for index, call in enumerate(native.file.CreateFile.call_args_list):
        assert call.args == (
            r"\\.\pipe\UACP.Authority.Submission.v1",
            probe.CLIENT_ACCESS_DIAGNOSTIC_MASKS[index],
            0,
            None,
            3,
            0x40000000,
            None,
        )
        handles[index].Close.assert_called_once_with()
    for wait in native.pipe.WaitNamedPipe.call_args_list:
        assert wait.args[0] == r"\\.\pipe\UACP.Authority.Submission.v1"
        assert 0 < wait.args[1] <= probe.CLIENT_ACCESS_WAIT_MILLISECONDS
    native.file.WriteFile.assert_not_called()
    assert all(attempt["bytes_sent"] == 0 for attempt in result["attempts"])
    assert all(attempt["identity_matches"] for attempt in result["attempts"])
    assert all(attempt["expected_sid"] == "S-1-5-21-1003"
               for attempt in result["attempts"])
    assert all(attempt["observed_sid"] == "S-1-5-21-1003"
               for attempt in result["attempts"])
    assert all(attempt["listener_before"]["status"] == "ready"
               for attempt in result["attempts"])
    assert all(attempt["listener_after"]["status"] == "ready"
               for attempt in result["attempts"])
    assert all(attempt["share_mode"] == 0 for attempt in result["attempts"])
    assert all(attempt["security_attributes"] is None
               for attempt in result["attempts"])
    assert all(attempt["creation_disposition"] == 3 for attempt in result["attempts"])
    assert all(attempt["flags"] == 0x40000000 for attempt in result["attempts"])
    assert all(attempt["template_handle"] is None for attempt in result["attempts"])


@pytest.mark.parametrize("winerror", [2, 121, 231])
def test_client_access_wait_retries_transient_pipe_absence(
    monkeypatch: pytest.MonkeyPatch, winerror: int,
) -> None:
    native = _client_access_native([
        _ClientAccessNativeError(winerror, "transient pipe absence"),
        True,
    ], [])
    monkeypatch.setattr(probe.time, "sleep", Mock())

    readiness = probe._wait_for_pipe(native, r"\\.\pipe\UACP.Authority.Submission.v1")

    assert readiness["status"] == "ready"
    assert readiness["calls"] == 2
    assert readiness["transient_errors"] == [{
        "error_type": "_ClientAccessNativeError",
        "error": "transient pipe absence",
        "winerror": winerror,
        "elapsed_seconds": readiness["transient_errors"][0]["elapsed_seconds"],
    }]
    assert readiness["elapsed_seconds"] < 2
    assert native.pipe.WaitNamedPipe.call_count == 2
    probe.time.sleep.assert_called()


def test_client_access_attempt_retries_readiness_but_not_createfile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = Mock()
    native = _client_access_native(
        [_ClientAccessNativeError(2, "transient absence"), True, True],
        handle,
    )
    monkeypatch.setattr(probe.time, "sleep", Mock())

    attempt = probe.client_access_attempt(native, 0x1)

    assert attempt["listener_before"]["status"] == "ready"
    assert attempt["listener_before"]["calls"] == 2
    assert len(attempt["listener_before"]["transient_errors"]) == 1
    assert attempt["createfile"]["status"] == "opened"
    assert native.file.CreateFile.call_count == 1
    assert native.pipe.WaitNamedPipe.call_count == 3
    handle.Close.assert_called_once_with()


def test_client_access_wait_repeated_absence_exhausts_absolute_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    native = _client_access_native(
        _ClientAccessNativeError(2, "pipe absent"),
        [],
    )
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds,
    ))

    readiness = probe._wait_for_pipe(native, r"\\.\pipe\UACP.Authority.Submission.v1")

    assert readiness["status"] == "timeout"
    assert readiness["deadline_exhausted"] is True
    assert readiness["winerror"] == 2
    assert readiness["last_error"]["winerror"] == 2
    assert readiness["calls"] > 1
    assert readiness["elapsed_seconds"] >= 2
    assert len(readiness["transient_errors"]) == readiness["calls"]


def test_client_access_wait_repeated_121_expires_at_absolute_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]

    def expire_wait(_endpoint: str, wait_milliseconds: int) -> None:
        assert 0 < wait_milliseconds <= 250
        clock[0] += wait_milliseconds / 1000
        raise _ClientAccessNativeError(121, "wait expired")

    native = _client_access_native(expire_wait, [])
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds,
    ))

    readiness = probe._wait_for_pipe(native, r"\\.\pipe\UACP.Authority.Submission.v1")

    assert readiness["status"] == "timeout"
    assert readiness["deadline_exhausted"] is True
    assert readiness["winerror"] == 121
    assert readiness["last_error"]["winerror"] == 121
    assert readiness["calls"] > 1
    assert readiness["elapsed_seconds"] >= 2
    assert readiness["transient_errors"]
    assert all(error["winerror"] == 121 for error in readiness["transient_errors"])
    assert all(0 < call.args[1] <= 250
               for call in native.pipe.WaitNamedPipe.call_args_list)


def test_client_access_attempt_121_then_ready_retries_wait_not_createfile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = Mock()
    clock = [0.0]
    wait_count = 0

    def expire_then_ready(_endpoint: str, wait_milliseconds: int) -> bool:
        nonlocal wait_count
        wait_count += 1
        assert 0 < wait_milliseconds <= 250
        if wait_count == 1:
            clock[0] += wait_milliseconds / 1000
            raise _ClientAccessNativeError(121, "first wait expired")
        return True

    native = _client_access_native(expire_then_ready, handle)
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds,
    ))

    attempt = probe.client_access_attempt(native, 0x3)

    assert attempt["listener_before"]["status"] == "ready"
    assert attempt["listener_before"]["calls"] == 2
    assert attempt["listener_before"]["transient_errors"][0]["winerror"] == 121
    assert attempt["createfile"]["status"] == "opened"
    assert native.file.CreateFile.call_count == 1
    assert attempt["listener_after"]["status"] == "ready"
    assert attempt["listener_before"]["elapsed_seconds"] < 2


def test_client_access_attempt_wait_121_timeout_does_not_call_createfile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]

    def expire_wait(_endpoint: str, wait_milliseconds: int) -> None:
        assert 0 < wait_milliseconds <= 250
        clock[0] += wait_milliseconds / 1000
        raise _ClientAccessNativeError(121, "wait expired")

    native = _client_access_native(expire_wait, Mock())
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds,
    ))

    attempt = probe.client_access_attempt(native, 0x2)

    assert attempt["listener_before"]["status"] == "timeout"
    assert attempt["listener_before"]["deadline_exhausted"] is True
    assert attempt["listener_before"]["winerror"] == 121
    assert attempt["createfile"]["status"] == "not_attempted"
    native.file.CreateFile.assert_not_called()


def test_client_access_wait_fails_nontransient_error_immediately() -> None:
    native = _client_access_native(
        [_ClientAccessNativeError(5, "access denied")],
        [],
    )

    readiness = probe._wait_for_pipe(native, r"\\.\pipe\UACP.Authority.Submission.v1")

    assert readiness["status"] == "listener_failure"
    assert readiness["winerror"] == 5
    assert readiness["calls"] == 1
    assert readiness["transient_errors"] == []
    assert native.pipe.WaitNamedPipe.call_count == 1


def test_client_access_attempt_preserves_failed_open_error() -> None:
    native = _client_access_native(
        [True, True],
        _ClientAccessNativeError(5, "Access is denied"),
    )

    attempt = probe.client_access_attempt(native, 0x100003)

    assert attempt["access_result"] == "failed"
    assert attempt["createfile"]["status"] == "failed"
    assert attempt["createfile"]["winerror"] == 5
    assert "Access is denied" in attempt["createfile"]["error"]
    assert attempt["close"]["status"] == "not_applicable"
    assert attempt["listener_after"]["status"] == "ready"
    assert attempt["sequence_valid"] is True
    assert attempt["bytes_sent"] == 0
    native.file.WriteFile.assert_not_called()


def test_client_access_attempt_records_close_failure_and_invalidates_sequence() -> None:
    handle = Mock()
    handle.Close.side_effect = _ClientAccessNativeError(6, "close failed")
    native = _client_access_native([True, True], handle)

    attempt = probe.client_access_attempt(native, 0x1)

    assert attempt["createfile"]["status"] == "opened"
    assert attempt["close"] == {
        "status": "failed",
        "error_type": "_ClientAccessNativeError",
        "error": "close failed",
        "winerror": 6,
    }
    assert attempt["listener_after"]["status"] == "ready"
    assert attempt["sequence_valid"] is False
    assert attempt["invalidated_reason"] == "client_handle_close_failed"


def test_client_access_matrix_marks_remaining_inconclusive_after_close_failure() -> None:
    handle = Mock()
    handle.Close.side_effect = _ClientAccessNativeError(6, "close failed")
    native = _client_access_native([True, True], handle)

    result = probe.client_access_matrix(native, "S-1-5-21-1003")

    assert result["sequence_valid"] is False
    assert result["invalidated_reason"] == "client_handle_close_failed"
    assert result["attempts"][0]["close"]["winerror"] == 6
    assert all(attempt["inconclusive"] for attempt in result["attempts"])
    assert all(attempt["createfile"]["status"] == "not_attempted"
               for attempt in result["attempts"][1:])
    assert native.file.CreateFile.call_count == 1


def test_client_access_matrix_invalidates_remaining_after_nontransient_recovery_failure(
) -> None:
    handle = Mock()
    native = _client_access_native([
        True,
        _ClientAccessNativeError(5, "listener unavailable"),
    ], handle)

    result = probe.client_access_matrix(native, "S-1-5-21-1003")

    assert result["sequence_valid"] is False
    assert result["invalidated_reason"] == "listener_failure"
    first = result["attempts"][0]
    assert first["createfile"]["status"] == "opened"
    assert first["listener_after"]["status"] == "listener_failure"
    assert first["inconclusive"] is True
    assert result["attempts"][1:] == [
        {
            "sequence": sequence,
            "desired_access": mask,
            "pipe_name": r"\\.\pipe\UACP.Authority.Submission.v1",
            "share_mode": 0,
            "security_attributes": None,
            "creation_disposition": 3,
            "flags": 0x40000000,
            "template_handle": None,
            "expected_sid": "S-1-5-21-1003",
            "observed_sid": "S-1-5-21-1003",
            "identity_matches": True,
            "createfile": {"status": "not_attempted"},
            "close": {"status": "not_applicable"},
            "listener_before": {"status": "not_attempted"},
            "listener_after": {"status": "not_attempted"},
            "access_result": "not_attempted",
            "sequence_valid": False,
            "inconclusive": True,
            "inconclusive_reason": "listener_failure",
            "bytes_sent": 0,
        }
        for sequence, mask in enumerate(probe.CLIENT_ACCESS_DIAGNOSTIC_MASKS[1:], 2)
    ]
    assert native.file.CreateFile.call_count == 1
    assert native.pipe.WaitNamedPipe.call_count == 2


def test_client_access_matrix_marks_remaining_after_121_deadline_inconclusive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    wait_count = 0

    def ready_then_expire(_endpoint: str, wait_milliseconds: int) -> bool:
        nonlocal wait_count
        wait_count += 1
        if wait_count == 1:
            return True
        assert 0 < wait_milliseconds <= 250
        clock[0] += wait_milliseconds / 1000
        raise _ClientAccessNativeError(121, "wait expired")

    handle = Mock()
    native = _client_access_native(ready_then_expire, handle)
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds,
    ))

    result = probe.client_access_matrix(native, "S-1-5-21-1003")

    assert result["sequence_valid"] is False
    assert result["invalidated_reason"] == "timeout"
    assert native.file.CreateFile.call_count == 1
    assert result["attempts"][0]["listener_after"]["status"] == "timeout"
    assert all(attempt["inconclusive"] for attempt in result["attempts"])


def test_client_access_matrix_identity_mismatch_tries_no_pipe_operations() -> None:
    native = _client_access_native([], [])

    result = probe.client_access_matrix(native, "S-1-5-21-expected")

    assert result["identity_matches"] is False
    assert result["sequence_valid"] is False
    assert result["invalidated_reason"] == "consumer_identity_mismatch"
    assert all(attempt["inconclusive"] for attempt in result["attempts"])
    assert native.file.CreateFile.call_count == 0
    assert native.pipe.WaitNamedPipe.call_count == 0


def test_client_access_coordinator_records_success_and_service_context(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
$Script:Identities = @{ consumer = 'S-1-5-21-1003' }
$Script:States = @(
    @{ pid = 3528; state = 4 },
    @{ pid = 3528; state = 4 }
)
$Script:StateIndex = 0
$Script:Captured = $null
$probe = @'
{
  "token": {"sid": "S-1-5-21-1003"},
  "data": {
    "diagnostic": {
      "pipe_name": "\\\\.\\pipe\\UACP.Authority.Submission.v1",
      "expected_sid": "S-1-5-21-1003",
      "observed_sid": "S-1-5-21-1003",
      "identity_matches": true,
      "masks": [1, 2, 3, 1048579],
      "sequence_valid": true,
      "invalidated_reason": null,
      "bytes_sent": 0,
      "attempts": [{
        "sequence": 1,
        "desired_access": 1,
        "pipe_name": "\\\\.\\pipe\\UACP.Authority.Submission.v1",
        "share_mode": 0,
        "security_attributes": null,
        "creation_disposition": 3,
        "flags": 1073741824,
        "template_handle": null,
        "expected_sid": "S-1-5-21-1003",
        "observed_sid": "S-1-5-21-1003",
        "identity_matches": true,
        "createfile": {"status": "opened"},
        "close": {"status": "closed"},
        "listener_before": {"status": "ready"},
        "listener_after": {"status": "ready"},
        "access_result": "opened",
        "sequence_valid": true,
        "inconclusive": false,
        "inconclusive_reason": null,
        "bytes_sent": 0
      }]
    }
  }
}
'@ | ConvertFrom-Json
$record = Invoke-UacpClientAccessDiagnostic `
    -GetAuthorityState {
        $state = $Script:States[$Script:StateIndex]
        $Script:StateIndex++
        return $state
    } `
    -InvokeProbe { return $probe } `
    -WriteEvidence {
        param([object]$Value)
        $Script:Captured = $Value
        $Value | ConvertTo-Json -Depth 20 -Compress |
            Set-Content -LiteralPath (
                Join-Path $EvidenceRoot 'pipe-access-matrix.json'
            ) -Encoding utf8
    }
$saved = Get-Content -LiteralPath (
    Join-Path $EvidenceRoot 'pipe-access-matrix.json'
) -Raw | ConvertFrom-Json
@{
    result = $record
    captured = $Script:Captured
    saved = $saved
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'client-access-coordinator.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "client-access-coordinator.json").read_text(encoding="utf-8-sig"),
    )
    assert record["captured"]["service_pid_before"] == 3528
    assert record["captured"]["service_pid_after"] == 3528
    assert record["captured"]["service_context_matches"] is True
    assert record["captured"]["consumer_token_matches"] is True
    assert record["captured"]["acceptance_substitution"] is False
    assert record["captured"]["attempts"][0]["sequence_valid"] is True
    assert record["captured"]["attempts"][0]["inconclusive"] is False
    assert record["captured"]["attempts"][0]["share_mode"] == 0
    assert record["captured"]["attempts"][0]["security_attributes"] is None
    assert record["captured"]["attempts"][0]["creation_disposition"] == 3
    assert record["captured"]["attempts"][0]["flags"] == 0x40000000
    assert record["captured"]["attempts"][0]["template_handle"] is None
    assert record["saved"] == record["captured"]
    assert record["result"]["token"]["sid"] == "S-1-5-21-1003"


def test_client_access_coordinator_preserves_inconclusive_evidence_on_service_change(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
$Script:Identities = @{ consumer = 'S-1-5-21-1003' }
$Script:States = @(
    @{ pid = 3528; state = 4 },
    @{ pid = 0; state = 1 }
)
$Script:StateIndex = 0
$Script:Captured = $null
$probe = @'
{
  "token": {"sid": "S-1-5-21-1003"},
  "data": {
    "diagnostic": {
      "pipe_name": "\\\\.\\pipe\\UACP.Authority.Submission.v1",
      "expected_sid": "S-1-5-21-1003",
      "observed_sid": "S-1-5-21-1003",
      "identity_matches": true,
      "masks": [1],
      "sequence_valid": true,
      "invalidated_reason": null,
      "bytes_sent": 0,
      "attempts": [{
        "sequence": 1,
        "desired_access": 1,
        "sequence_valid": true,
        "inconclusive": false,
        "inconclusive_reason": null
      }]
    }
  }
}
'@ | ConvertFrom-Json
$message = $null
try {
    Invoke-UacpClientAccessDiagnostic `
        -GetAuthorityState {
            $state = $Script:States[$Script:StateIndex]
            $Script:StateIndex++
            return $state
        } `
        -InvokeProbe { return $probe } `
        -WriteEvidence { param([object]$Value) $Script:Captured = $Value }
    throw 'Client access diagnostic unexpectedly succeeded'
} catch {
    $message = $_.Exception.Message
}
@{
    message = $message
    captured = $Script:Captured
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'client-access-inconclusive.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "client-access-inconclusive.json").read_text(encoding="utf-8-sig"),
    )
    assert "service PID/state changed or service was not running" in record["message"]
    assert record["captured"]["service_pid_before"] == 3528
    assert record["captured"]["service_pid_after"] == 0
    assert record["captured"]["service_context_matches"] is False
    assert record["captured"]["acceptance_substitution"] is False
    assert record["captured"]["invalidated_reason"] == (
        "Authority service PID/state changed or service was not running"
    )
    assert record["captured"]["sequence_valid"] is False
    assert record["captured"]["attempts"][0]["inconclusive"] is True
    assert record["captured"]["attempts"][0]["inconclusive_reason"] == (
        "Authority service PID/state changed or service was not running"
    )


def test_client_access_coordinator_rejects_non_running_service_with_same_pid(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
$Script:Identities = @{ consumer = 'S-1-5-21-1003' }
$Script:States = @(
    @{ pid = 3528; state = 4 },
    @{ pid = 3528; state = 2 }
)
$Script:StateIndex = 0
$Script:Captured = $null
$probe = '{"token":{"sid":"S-1-5-21-1003"},"data":{"diagnostic":{"pipe_name":"\\\\.\\pipe\\fixture","expected_sid":"S-1-5-21-1003","observed_sid":"S-1-5-21-1003","identity_matches":true,"masks":[1],"sequence_valid":true,"invalidated_reason":null,"bytes_sent":0,"attempts":[{"sequence":1,"desired_access":1,"sequence_valid":true,"inconclusive":false,"inconclusive_reason":null}]}}}' |
    ConvertFrom-Json
$message = $null
try {
    Invoke-UacpClientAccessDiagnostic `
        -GetAuthorityState {
            $state = $Script:States[$Script:StateIndex]
            $Script:StateIndex++
            return $state
        } `
        -InvokeProbe { return $probe } `
        -WriteEvidence { param([object]$Value) $Script:Captured = $Value }
} catch {
    $message = $_.Exception.Message
}
@{
    message = $message
    captured = $Script:Captured
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'client-access-non-running.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "client-access-non-running.json").read_text(encoding="utf-8-sig"),
    )
    assert record["captured"]["service_pid_before"] == record["captured"]["service_pid_after"] == 3528
    assert record["captured"]["service_state_before"] == 4
    assert record["captured"]["service_state_after"] == 2
    assert record["captured"]["service_context_matches"] is False
    assert "not running" in record["captured"]["invalidated_reason"]
    assert record["captured"]["attempts"][0]["inconclusive"] is True
    assert "not running" in record["message"]


def test_client_access_coordinator_preserves_earlier_valid_attempt_after_later_failure(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
$Script:Identities = @{ consumer = 'S-1-5-21-1003' }
$probe = @'
{
  "token": {"sid": "S-1-5-21-1003"},
  "data": {
    "diagnostic": {
      "pipe_name": "\\\\.\\pipe\\UACP.Authority.Submission.v1",
      "expected_sid": "S-1-5-21-1003",
      "observed_sid": "S-1-5-21-1003",
      "identity_matches": true,
      "masks": [1, 2],
      "sequence_valid": false,
      "invalidated_reason": "listener_failure",
      "bytes_sent": 0,
      "attempts": [
        {
          "sequence": 1,
          "desired_access": 1,
          "sequence_valid": true,
          "inconclusive": false,
          "inconclusive_reason": null
        },
        {
          "sequence": 2,
          "desired_access": 2,
          "sequence_valid": false,
          "inconclusive": true,
          "inconclusive_reason": "listener_failure"
        }
      ]
    }
  }
}
'@ | ConvertFrom-Json
$Script:Captured = $null
$message = $null
try {
    Invoke-UacpClientAccessDiagnostic `
        -GetAuthorityState { @{ pid = 3528; state = 4 } } `
        -InvokeProbe { return $probe } `
        -WriteEvidence { param([object]$Value) $Script:Captured = $Value }
} catch {
    $message = $_.Exception.Message
}
@{
    message = $message
    captured = $Script:Captured
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'client-access-later-failure.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "client-access-later-failure.json").read_text(encoding="utf-8-sig"),
    )
    assert "listener_failure" in record["message"]
    attempts = record["captured"]["attempts"]
    assert attempts[0]["sequence_valid"] is True
    assert attempts[0]["inconclusive"] is False
    assert attempts[0]["inconclusive_reason"] is None
    assert attempts[1]["sequence_valid"] is False
    assert attempts[1]["inconclusive"] is True
    assert attempts[1]["inconclusive_reason"] == "listener_failure"
    assert record["captured"]["sequence_valid"] is False


def test_client_access_coordinator_retention_failure_preserves_sequence_error(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
$Script:Identities = @{ consumer = 'S-1-5-21-1003' }
$probe = @'
{
  "token": {"sid": "S-1-5-21-1003"},
  "data": {
    "diagnostic": {
      "pipe_name": "\\\\.\\pipe\\UACP.Authority.Submission.v1",
      "expected_sid": "S-1-5-21-1003",
      "observed_sid": "S-1-5-21-1003",
      "identity_matches": true,
      "masks": [1],
      "sequence_valid": false,
      "invalidated_reason": "timeout",
      "bytes_sent": 0,
      "attempts": [{
        "sequence": 1,
        "desired_access": 1,
        "sequence_valid": false,
        "inconclusive": true,
        "inconclusive_reason": "timeout"
      }]
    }
  }
}
'@ | ConvertFrom-Json
$message = $null
try {
    Invoke-UacpClientAccessDiagnostic `
        -GetAuthorityState { @{ pid = 3528; state = 4 } } `
        -InvokeProbe { return $probe } `
        -WriteEvidence {
            param([object]$Value)
            $Script:Captured = $Value
            throw 'injected evidence retention failure'
        }
    throw 'Client access diagnostic unexpectedly succeeded'
} catch {
    $message = $_.Exception.Message
}
@{ message = $message; captured = $Script:Captured } | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'client-access-retention-failure.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "client-access-retention-failure.json").read_text(encoding="utf-8-sig"),
    )
    assert "injected evidence retention failure" in record["message"]
    assert "original: timeout" in record["message"]
    assert record["captured"]["sequence_valid"] is False
    assert record["captured"]["invalidated_reason"] == "timeout"
    assert record["captured"]["service_context_matches"] is True
    assert record["captured"]["consumer_token_matches"] is True
    assert record["captured"]["acceptance_substitution"] is False
    assert record["captured"]["masks"] == [1]
    assert record["captured"]["attempts"][0]["inconclusive"] is True
    assert record["captured"]["attempts"][0]["inconclusive_reason"] == "timeout"


def test_client_access_diagnostic_precedes_and_does_not_replace_p05_check() -> None:
    coordinator = (
        Path(__file__).resolve().parents[2] / "scripts" /
        "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    ).read_text(encoding="utf-8")
    diagnostic = coordinator.index("Invoke-UacpClientAccessDiagnostic | Out-Null")
    production_check = coordinator.index(
        "$submitted = Invoke-UacpProbe -Role consumer -Plan @{ action = 'submission' }",
    )
    retained_p05 = coordinator.index("Add-UacpObservation -Id P05-consumer")
    assert diagnostic < production_check < retained_p05


@pytest.mark.parametrize("runtime", ("powershell", "pwsh"))
def test_authority_startup_failure_preserves_p01_and_captures_service_evidence(
    runtime: str, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if os.name != "nt" or executable is None:
        pytest.skip(f"Windows {runtime} runtime is unavailable")
    source = r"""
function Write-UacpJson {
    param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][object]$Value)
    $parent = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $parent -ErrorAction Stop | Out-Null
    $Value | ConvertTo-Json -Depth 12 -Compress |
        Set-Content -LiteralPath $Path -Encoding utf8 -ErrorAction Stop
}
$Script:Journal = @{ errors = @() }
$Script:Rows = @{
    'P01-install' = @{ outcome = 'pass' }
    'native_query_setup' = @{ outcome = 'not executed' }
    'P05-consumer' = @{ outcome = 'not executed' }
}
New-Item -ItemType Directory -Force -Path $Script:StateRoot -ErrorAction Stop | Out-Null
Write-UacpJson -Path (Join-Path $Script:StateRoot 'authority-query-setup.json') -Value @{
    status = 'failed'; phase = 'authority_service_startup_query_setup'
    error = 'Authority startup setup failed'; winerror = 5
}
function Start-UacpService {
    param([Parameter(Mandatory = $true)][string]$Name)
    throw 'Authority startup setup failed; winerror=5'
}
$Script:SetupDiagnostic.phase = 'authority_service_owned_query_setup'
$Script:ActiveAssertion = 'native_query_setup'
try {
    $authority = Start-UacpService -Name UACPAuthority
} catch {
    $message = $_.Exception.Message
    Capture-UacpStartupQueryEvidence -OriginalError $message
    foreach ($row in $Script:Rows.Values) {
        if ($row.outcome -eq 'not executed') { $row.outcome = 'blocked' }
    }
}
$record = @{
    p01 = $Script:Rows['P01-install'].outcome
    setup = $Script:Rows['native_query_setup'].outcome
    downstream = $Script:Rows['P05-consumer'].outcome
    setup_diagnostic = $Script:SetupDiagnostic
    retained = Test-Path -LiteralPath (Join-Path $EvidenceRoot 'authority-query-setup.json')
}
$record | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'startup-failure-control.json') -Encoding utf8
"""
    result = run_powershell_helpers(executable, tmp_path, source)
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads((tmp_path / "startup-failure-control.json").read_text(encoding="utf-8-sig"))
    assert record["p01"] == "pass"
    assert record["setup"] == "blocked"
    assert record["downstream"] == "blocked"
    assert record["retained"] is True
    assert record["setup_diagnostic"]["phase"] == "authority_service_owned_query_setup"
    assert record["setup_diagnostic"]["service_setup_evidence"]["status"] == "failed"
    assert record["setup_diagnostic"]["original_error"] == "Authority startup setup failed; winerror=5"

    coordinator = (
        Path(__file__).resolve().parents[2] / "scripts" /
        "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    ).read_text(encoding="utf-8")
    p01_observation = coordinator.index("Add-UacpObservation -Id P01-install")
    setup_phase = coordinator.index("$Script:SetupDiagnostic.phase = 'authority_service_owned_query_setup'", p01_observation)
    active_assertion = coordinator.index("$Script:ActiveAssertion = 'native_query_setup'", setup_phase)
    authority_start = coordinator.index("Start-UacpService -Name UACPAuthority", active_assertion)
    assert p01_observation < setup_phase < active_assertion < authority_start
    assert "Capture-UacpStartupQueryEvidence -OriginalError $message" in coordinator


def test_pipe_security_evidence_capture_writes_per_channel_and_summary_successfully(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
function Write-UacpJson {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    $Value | ConvertTo-Json -Depth 20 -Compress |
        Set-Content -LiteralPath $Path -Encoding utf8 -ErrorAction Stop
}
New-Item -ItemType Directory -Force -Path $Script:StateRoot -ErrorAction Stop | Out-Null
$source = Join-Path $Script:StateRoot 'authority-pipe-submission-security.json'
@{
    channel = 'submission'
    status = 'complete'
    observed = @{
        dacl = @{ status = 'observed'; aces = @() }
        mandatory_label = @{ status = 'unavailable'; labels = @() }
    }
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath $source -Encoding utf8
$original = 'CreateFile access denied; winerror=5'
$summary = Capture-UacpPipeSecurityEvidence -OriginalError $original
$retained = Get-Content -LiteralPath (
    Join-Path $EvidenceRoot 'authority-pipe-submission-security.json'
) -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
$summaryPath = Join-Path $EvidenceRoot 'authority-pipe-security.json'
$savedSummary = Get-Content -LiteralPath $summaryPath -Raw -ErrorAction Stop |
    ConvertFrom-Json -ErrorAction Stop
@{
    original = $original
    summary = $summary
    saved_summary = $savedSummary
    retained = $retained
} | ConvertTo-Json -Depth 12 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'pipe-security-capture.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "pipe-security-capture.json").read_text(encoding="utf-8-sig"),
    )
    channels = {entry["channel"]: entry for entry in record["summary"]["channels"]}
    assert record["original"] == "CreateFile access denied; winerror=5"
    assert record["summary"]["original_error"] == record["original"]
    assert channels["submission"]["status"] == "retained"
    assert list(channels) == ["submission"]
    assert record["retained"]["observed"]["dacl"]["status"] == "observed"
    assert record["retained"]["observed"]["mandatory_label"]["status"] == "unavailable"
    assert record["summary"]["errors"] == []
    assert record["saved_summary"] == record["summary"]


def test_pipe_security_evidence_capture_preserves_original_error_on_summary_failure(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
New-Item -ItemType Directory -Force -Path $Script:StateRoot -ErrorAction Stop | Out-Null
@{ channel = 'submission'; status = 'complete' } |
    ConvertTo-Json -Depth 5 -Compress |
    Set-Content -LiteralPath (
        Join-Path $Script:StateRoot 'authority-pipe-submission-security.json'
    ) -Encoding utf8
function Write-UacpJson {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    throw 'injected summary writer failure'
}
$original = 'original connection failure'
$summary = Capture-UacpPipeSecurityEvidence -OriginalError $original
@{
    original = $original
    summary = $summary
    summary_exists = Test-Path -LiteralPath (
        Join-Path $EvidenceRoot 'authority-pipe-security.json'
    )
    channel_copy_exists = Test-Path -LiteralPath (
        Join-Path $EvidenceRoot 'authority-pipe-submission-security.json'
    )
} | ConvertTo-Json -Depth 10 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'pipe-security-summary-failure.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "pipe-security-summary-failure.json").read_text(encoding="utf-8-sig"),
    )
    channels = {entry["channel"]: entry for entry in record["summary"]["channels"]}
    assert record["summary"]["original_error"] == record["original"] == "original connection failure"
    assert channels["submission"]["status"] == "retained"
    assert record["channel_copy_exists"] is True
    assert record["summary_exists"] is False
    assert len(record["summary"]["errors"]) == 1
    assert "injected summary writer failure" in record["summary"]["errors"][0]


def test_pipe_security_evidence_capture_preserves_original_error_on_copy_failure(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
New-Item -ItemType Directory -Force -Path $Script:StateRoot -ErrorAction Stop | Out-Null
@{ channel = 'submission'; status = 'partial' } |
    ConvertTo-Json -Depth 5 -Compress |
    Set-Content -LiteralPath (
        Join-Path $Script:StateRoot 'authority-pipe-submission-security.json'
    ) -Encoding utf8
function Write-UacpJson {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    $Value | ConvertTo-Json -Depth 20 -Compress |
        Set-Content -LiteralPath $Path -Encoding utf8 -ErrorAction Stop
}
function Copy-Item {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$LiteralPath,
        [Parameter(Mandatory = $true)][string]$Destination,
        [switch]$Force
    )
    if ($Destination -like '*submission*') {
        throw 'injected submission copy failure'
    }
    Microsoft.PowerShell.Management\Copy-Item @PSBoundParameters
}
$original = 'original connection failure'
$summary = Capture-UacpPipeSecurityEvidence -OriginalError $original
@{
    original = $original
    summary_original = $summary.original_error
    errors = @($summary.errors)
    channels = @($summary.channels)
} | ConvertTo-Json -Depth 10 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'pipe-security-copy-failure.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "pipe-security-copy-failure.json").read_text(encoding="utf-8-sig"),
    )
    channels = {entry["channel"]: entry for entry in record["channels"]}
    assert record["summary_original"] == record["original"] == "original connection failure"
    assert channels["submission"]["status"] == "retention_failed"
    assert "injected submission copy failure" in channels["submission"]["error"]
    assert len(record["errors"]) == 1
    saved_summary = json.loads(
        (tmp_path / "authority-pipe-security.json").read_text(encoding="utf-8-sig"),
    )
    assert saved_summary["original_error"] == record["original"]
    assert saved_summary["errors"] == record["errors"]


def test_pipe_security_evidence_capture_preserves_original_error_when_source_missing(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, r"""
function Write-UacpJson {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][object]$Value
    )
    $Value | ConvertTo-Json -Depth 20 -Compress |
        Set-Content -LiteralPath $Path -Encoding utf8 -ErrorAction Stop
}
$original = 'original startup failure'
$summary = Capture-UacpPipeSecurityEvidence -OriginalError $original
@{
    original = $original
    summary = $summary
} | ConvertTo-Json -Depth 10 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'pipe-security-missing.json') -Encoding utf8
"""
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        (tmp_path / "pipe-security-missing.json").read_text(encoding="utf-8-sig"),
    )
    channels = {entry["channel"]: entry for entry in record["summary"]["channels"]}
    assert record["summary"]["original_error"] == record["original"] == "original startup failure"
    assert channels["submission"]["status"] == "unavailable"
    assert "not retained" in channels["submission"]["error"]
    assert len(record["summary"]["errors"]) == 1
    saved_summary = json.loads(
        (tmp_path / "authority-pipe-security.json").read_text(encoding="utf-8-sig"),
    )
    assert saved_summary == record["summary"]


@pytest.mark.parametrize("runtime", ("powershell", "pwsh"))
def test_query_rights_readback_failure_preserves_intent_separate_from_observation(
    runtime: str, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if os.name != "nt" or executable is None:
        pytest.skip(f"Windows {runtime} runtime is unavailable")
    source = r"""
$result = New-Object UacpAcceptanceNative+QueryRightsDiagnosticResult
$result.processDaclUpdateSucceeded = $true
$result.processDaclUpdateIntent = 'INTENDED-PROCESS-DACL'
$result.tokenDaclUpdateSucceeded = $true
$result.tokenDaclUpdateIntent = 'INTENDED-TOKEN-DACL'
$result.originalError = 'OpenProcessToken query ACL'
$result.tokenOpenWinerror = 5
$result.tokenHandleAcquired = $false
$result.tokenHandleCloseAttempted = $false
$result.tokenHandleCloseSucceeded = $false
$result.diagnosticError = 'token_after=readback unavailable'
$result | ConvertTo-Json -Depth 10 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'setup-diagnostic-readback.json') -Encoding utf8
"""
    result = run_powershell_helpers(executable, tmp_path, source)
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads((tmp_path / "setup-diagnostic-readback.json").read_text(encoding="utf-8-sig"))
    assert record["processDaclAfter"] is None
    assert record["tokenDaclAfter"] is None
    assert record["processDaclUpdateIntent"] == "INTENDED-PROCESS-DACL"
    assert record["tokenDaclUpdateIntent"] == "INTENDED-TOKEN-DACL"
    assert record["originalError"] == "OpenProcessToken query ACL"
    assert record["tokenOpenWinerror"] == 5


def test_query_rights_diagnostic_preserves_original_error_and_partial_setup_evidence() -> None:
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    source = coordinator.read_text(encoding="utf-8")
    assert "public sealed class QueryRightsDiagnosticResult" in source
    assert "processDaclUpdateSucceeded" in source
    assert "tokenOpenWinerror" in source
    assert "tokenDaclUpdateSucceeded" in source
    assert "SecurityDescriptorSnapshot" in source
    assert "ownerGroupDacl" in source
    assert "processHandleCloseSucceeded" in source
    assert "tokenHandleCloseSucceeded" in source
    assert "public static QueryRightsDiagnosticResult QueryRightsObservation(int pid)" in source
    assert "OpenProcessToken(process,0x60008,out token)" in source
    assert "Set-UacpQueryPermission" not in source
    assert "processDaclAfter=SecurityDescriptorSnapshot(process)" in source
    assert "tokenDaclAfter=SecurityDescriptorSnapshot(token)" in source
    assert "privilegeStates" in source
    assert "public string[] privilegeStates" in source
    assert "coordinator_identity" in source
    assert "authority_identity" in source


@pytest.mark.parametrize("mutation", ("missing", "contract-mismatch", "inventory-mismatch"))
def test_p01_separate_provenance_files_are_validated(
    contract_fixture: tuple[dict, Path], mutation: str,
) -> None:
    raw, root = contract_fixture
    row = next(item for item in raw["assertions"] if item["id"] == "P01-install")
    refs = {reference["kind"]: reference for reference in row["evidence"]}
    if mutation == "missing":
        row["evidence"] = [reference for reference in row["evidence"] if reference["kind"] != "source_contract"]
    elif mutation == "contract-mismatch":
        path = root / refs["source_contract"]["path"]
        value = json.loads(path.read_text(encoding="utf-8"))
        value["approved_source_revision"] = "2" * 40
        path.write_text(json.dumps(value), encoding="utf-8")
        refs["source_contract"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    elif mutation == "inventory-mismatch":
        path = root / refs["deployment"]["path"]
        value = json.loads(path.read_text(encoding="utf-8"))
        value["approved_source"]["unexpected.py"] = "1" * 64
        path.write_text(json.dumps(value), encoding="utf-8")
        refs["deployment"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("assertion_id", (
    "P05-cross-reviewer-challenge", "P05-unconfigured-submission",
    "P05-unconfigured-reviewer", "P05-unconfigured-validator",
))
@pytest.mark.parametrize("outcome", ("missing", "blocked"))
def test_new_identity_boundaries_are_mandatory(
    contract_fixture: tuple[dict, Path], assertion_id: str, outcome: str,
) -> None:
    raw, root = contract_fixture
    if outcome == "missing":
        raw["assertions"] = [row for row in raw["assertions"] if row["id"] != assertion_id]
    else:
        next(row for row in raw["assertions"] if row["id"] == assertion_id)["outcome"] = outcome
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("role", ("reviewer_other", "unconfigured"))
def test_new_actual_identity_bindings_are_required(contract_fixture: tuple[dict, Path], role: str) -> None:
    raw, root = contract_fixture
    del raw["identities"][role]
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.fixture
def reviewer_proof() -> dict[str, Any]:
    report = {"candidate_id": "candidate"}
    digest = probe.canonical_digest(report)
    prepared = {"report": report, "report_digest": digest, "challenge_id": "challenge-a",
                "challenge_expires_at": "2099-01-01T00:00:00+00:00"}
    request = {"operation": "review", "candidate_id": "candidate", "challenge_id": "challenge-a",
               "report_digest": digest, "decision": "RequestChanges", "reason": "Synthetic acceptance review"}
    before = {"passed": True, "challenge": {
        "id": "challenge-a", "candidate_id": "candidate", "reviewer_sid": "reviewer-a",
        "report_digest": digest, "expires_at": prepared["challenge_expires_at"], "consumed": 0,
    }, "decisions": [{"id": "earlier", "candidate_id": "candidate", "reason": "preserve this record"}]}
    after = copy.deepcopy(before)
    after["challenge"]["consumed"] = 1
    after["decisions"].append({"id": "new", "candidate_id": "candidate", "reviewer_sid": "reviewer-a",
                              "report_digest": digest, "decision": "RequestChanges", "reason": request["reason"]})
    return {
        "owner_sid": "reviewer-a", "other_sid": "reviewer-b",
        "owner_token": {"sid": "reviewer-a"}, "other_token": {"sid": "reviewer-b"},
        "owner_submission_token": {"sid": "reviewer-a"}, "other_authorized_token": {"sid": "reviewer-b"},
        "prepared": prepared, "authorized_other": {**prepared, "challenge_id": "challenge-b"},
        "request": request, "before": before, "rejected": copy.deepcopy(before), "after": after,
        "foreign_reply": {"request_sent": True, "response": {
            "ok": False, "error": "Review challenge is stale, consumed or does not match the reviewer/report"}},
        "owner_reply": {"request_sent": True, "response": {
            "ok": True, "result": {"decision_id": "new", "activation_eligible": False, "approval_eligible": False}}},
    }


def test_cross_reviewer_proof_requires_rejection_then_original_owner_admission(
    reviewer_proof: dict[str, Any],
) -> None:
    assert probe.reviewer_binding(reviewer_proof) == {"passed": True, "decision_id": "new"}


@pytest.mark.parametrize("mutation", (
    "different-request", "wrong-token", "unauthorized-other", "wrong-refusal", "consumed-on-rejection",
    "decision-on-rejection", "owner-refused", "old-decision-changed", "wrong-new-owner", "not-consumed",
    "multiple-decisions",
))
def test_cross_reviewer_proof_rejects_incomplete_boundary_evidence(
    reviewer_proof: dict[str, Any], mutation: str,
) -> None:
    if mutation == "different-request":
        reviewer_proof["request"]["report_digest"] = "wrong"
    elif mutation == "wrong-token":
        reviewer_proof["other_token"]["sid"] = "reviewer-a"
    elif mutation == "unauthorized-other":
        reviewer_proof["authorized_other"]["report_digest"] = "wrong"
    elif mutation == "wrong-refusal":
        reviewer_proof["foreign_reply"] = {"winerror": 5, "stage": "connect", "request_sent": False}
    elif mutation == "consumed-on-rejection":
        reviewer_proof["rejected"]["challenge"]["consumed"] = 1
    elif mutation == "decision-on-rejection":
        reviewer_proof["rejected"]["decisions"].append({"id": "unexpected"})
    elif mutation == "owner-refused":
        reviewer_proof["owner_reply"]["response"]["ok"] = False
    elif mutation == "old-decision-changed":
        reviewer_proof["after"]["decisions"][0]["reason"] = "changed"
    elif mutation == "wrong-new-owner":
        reviewer_proof["after"]["decisions"][-1]["reviewer_sid"] = "reviewer-b"
    elif mutation == "not-consumed":
        reviewer_proof["after"]["challenge"]["consumed"] = 0
    elif mutation == "multiple-decisions":
        reviewer_proof["after"]["decisions"].append({
            **reviewer_proof["after"]["decisions"][-1], "id": "second-new-decision",
        })
    with pytest.raises(probe.AuthorityError):
        probe.reviewer_binding(reviewer_proof)


def test_prepare_review_does_not_consume_or_change_the_cross_account_request(
    monkeypatch: pytest.MonkeyPatch, reviewer_proof: dict[str, Any],
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def accept(channel: str, request: dict[str, Any]) -> dict[str, Any]:
        calls.append((channel, request))
        return reviewer_proof["prepared"]

    monkeypatch.setattr(probe, "accepted", accept)
    result = probe.prepare_review({"candidate_id": "candidate"})
    assert calls == [("reviewer", {"operation": "review_report", "candidate_id": "candidate"})]
    assert result["request"] == reviewer_proof["request"]


@pytest.mark.parametrize("stage,code,sent,expected", (
    ("connect", 5, False, True), ("server_identity", 5, False, False),
    ("response", 5, True, False), ("connect", 2, False, False),
))
def test_unconfigured_denial_requires_native_connect_access_denied(
    monkeypatch: pytest.MonkeyPatch, stage: str, code: int, sent: bool, expected: bool,
) -> None:
    reply = {"stage": stage, "winerror": code, "request_sent": sent}
    monkeypatch.setattr(probe, "exchange", lambda channel, request: reply)
    plan = {"channel": "validator", "request": {"operation": "claim"}}
    if expected:
        assert probe.unconfigured_request(plan) == {"reply": reply, "passed": True}
    else:
        with pytest.raises(probe.AuthorityError, match="Unconfigured connection was not denied"):
            probe.unconfigured_request(plan)


def test_review_state_scopes_complete_records_without_modifying_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    database = tmp_path / "authority.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE challenges (id TEXT, candidate_id TEXT, reviewer_sid TEXT, consumed INTEGER);
            CREATE TABLE review_decisions (id TEXT, candidate_id TEXT, reviewer_sid TEXT, reason TEXT);
            INSERT INTO challenges VALUES ('a','candidate','reviewer-a',0),('b','other','reviewer-b',0);
            INSERT INTO review_decisions VALUES ('old','candidate','reviewer-a','unchanged'),
                                                ('unrelated','other','reviewer-b','not in this snapshot');
        """)
    before = database.read_bytes()
    monkeypatch.setattr(probe, "AUTHORITY_DATABASE", database)
    result = probe.review_state({"challenge_id": "a", "candidate_id": "candidate"})
    assert result["challenge"] == {"id": "a", "candidate_id": "candidate", "reviewer_sid": "reviewer-a", "consumed": 0}
    assert result["decisions"] == [{"id": "old", "candidate_id": "candidate",
                                   "reviewer_sid": "reviewer-a", "reason": "unchanged"}]
    with pytest.raises(probe.AuthorityError, match="Scoped review challenge is missing"):
        probe.review_state({"challenge_id": "b", "candidate_id": "candidate"})
    assert database.read_bytes() == before


@pytest.mark.parametrize("mutation", (
    "missing", "duplicate", "unknown", "identity", "host", "missing-proof", "wrong-hash",
    "blocked", "not executed", "failed-cleanup", "fixture-failed", "checkpoint", "journal",
    "wrong-sha", "wrong-baseline", "wrong-approved-source", "wrong-tested-checkout",
    "wrong-source-contract", "wrong-p01-source-proof",
))
def test_incomplete_or_invalid_observations_never_accept(
    contract_fixture: tuple[dict, Path], mutation: str,
) -> None:
    raw, root = contract_fixture
    raw = copy.deepcopy(raw)
    row = raw["assertions"][0]
    if mutation == "missing":
        raw["assertions"].pop()
    elif mutation == "duplicate":
        raw["assertions"].append(copy.deepcopy(row))
    elif mutation == "unknown":
        row["id"] = "invented-check"
    elif mutation == "identity":
        row["observed_sid"] = "S-1-5-18"
    elif mutation == "host":
        row["host"] = "fixture"
    elif mutation == "missing-proof":
        row["evidence"].pop()
    elif mutation == "wrong-hash":
        row["evidence"][0]["sha256"] = "0" * 64
    elif mutation in {"blocked", "not executed"}:
        row["outcome"] = mutation
    elif mutation == "failed-cleanup":
        raw["assertions"][-1]["outcome"] = "fail"
    elif mutation == "fixture-failed":
        raw["fixture_result"] = "failure"
    elif mutation == "checkpoint":
        raw["production_checkpoint_passed"] = False
    elif mutation == "journal":
        raw["journal_errors"] = ["Native prerequisite unverified"]
    elif mutation == "wrong-sha":
        raw["sha"] = "2" * 40
    elif mutation == "wrong-baseline":
        raw["baseline"] = "2" * 40
    elif mutation == "wrong-approved-source":
        raw["approved_source_revision"] = "2" * 40
    elif mutation == "wrong-tested-checkout":
        raw["tested_checkout_sha"] = "2" * 40
    elif mutation == "wrong-source-contract":
        raw["source_contract"]["source_guard"] = "fail"
    elif mutation == "wrong-p01-source-proof":
        proof = root / "P01-source_contract.json"
        proof_value = json.loads(proof.read_text(encoding="utf-8"))
        proof_value["installed_source_matches_approved_revision"] = False
        proof.write_text(json.dumps(proof_value), encoding="utf-8")
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


def test_evidence_cannot_escape_artifact(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    raw["assertions"][0]["evidence"][0]["path"] = "..\\outside.json"
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("outcome,artifact_id,digest", (
    ("failure", "1", "a" * 64), ("skipped", "1", "a" * 64),
    ("success", "", "a" * 64), ("success", "0", "a" * 64),
    ("success", "1", ""), ("success", "1", "not-a-digest"),
))
def test_failed_or_missing_upload_receipts_refuse(outcome: str, artifact_id: str, digest: str) -> None:
    with pytest.raises(ValueError):
        assertions.upload_receipt(outcome, artifact_id, digest)


def test_index_requires_report_and_both_core_receipts(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    report = assertions.validate_report(raw, root, SHA)
    receipt = assertions.upload_receipt("success", "1", "a" * 64)
    result = assertions.result_index(report, SHA, "success", receipt, receipt)
    assert result["sha"] == SHA
    assert "index" not in result
    report["eligible_for_acceptance"] = False
    with pytest.raises(ValueError):
        assertions.result_index(report, SHA, "success", receipt, receipt)


def test_gate_wait_fits_remaining_deadline() -> None:
    assert host.wait_budget(5.0, 4.8) == 0
    assert host.wait_budget(5.0, 3.0) == 1.75
    assert host.wait_budget(None, 100.0) == 2.0


def test_partial_gate_precedes_timeout_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    monkeypatch.setattr(production.time, "monotonic", lambda: now[0])
    calls: list[float] = []

    class FixtureTransport(production.WindowsSecurity):
        def __init__(self) -> None:
            self.fixture = True

        def write(self, handle: Any, data: bytes, timeout: float) -> None:
            calls.append(timeout)

    line = host.remaining_line(production.write_frame)

    def trace(frame: FrameType, event: str, argument: Any) -> Any:
        if frame.f_code is production.write_frame.__code__ and event == "line":
            if frame.f_lineno == line and frame.f_locals.get("offset") == 65536:
                now[0] += 2.0
        return trace

    previous = sys.gettrace()
    try:
        sys.settrace(trace)
        production.write_frame(FixtureTransport(), object(), {"result": "x" * 70000})
    finally:
        sys.settrace(previous)
    assert calls == [5.0, 3.0]


def test_report_emits_failed_junit_for_missing_checks(tmp_path: Path) -> None:
    result = assertions.validate_report({}, tmp_path, SHA)
    output = tmp_path / "report.json"
    assertions.write_report(result, output)
    assert not json.loads(output.read_text())["eligible_for_acceptance"]
    assert "<failure" in output.with_suffix(".xml").read_text()


def test_incomplete_validated_report_cannot_be_indexed(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    report = assertions.validate_report(raw, root, SHA)
    report["assertions"].pop()
    receipt = assertions.upload_receipt("success", "1", "a" * 64)
    with pytest.raises(ValueError, match="complete"):
        assertions.result_index(report, SHA, "success", receipt, receipt)


@pytest.mark.parametrize("change", (
    {}, {"AUTHORIZED": "false"}, {"REVIEWED_SHA": "2" * 40},
    {"EVENT_REF": "refs/heads/main"}, {"EVENT_REPOSITORY": "other/repository"}, {"STAGE": "unknown"},
))
def test_actual_manual_validation_script_is_failure_closed(change: dict[str, str]) -> None:
    import yaml
    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())
    command = workflow["jobs"]["validate_dispatch"]["steps"][0]["run"]
    script = command.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    environment = {**os.environ, "STAGE": "windows-acceptance", "REVIEWED_SHA": SHA,
                   "AUTHORIZED": "true", "EVENT_SHA": SHA,
                   "EVENT_REF": "refs/heads/review/lifecycle-authority-containment",
                   "EVENT_REPOSITORY": "Alan-VZ/universal-agent-control-plane",
                   "INITIAL_DIAGNOSTIC": "false", **change}
    result = subprocess.run([sys.executable, "-c", script], env=environment, capture_output=True,
                            text=True, check=False)
    assert (result.returncode == 0) is (not change)


@pytest.mark.parametrize("stage,allowed", [
    ("windows-acceptance", True), ("ordinary", False), ("four-case-reproduction", False),
])
def test_initial_diagnostic_dispatch_is_explicitly_limited_to_acceptance(stage: str, allowed: bool) -> None:
    import yaml
    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())
    command = workflow["jobs"]["validate_dispatch"]["steps"][0]["run"]
    script = command.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    environment = {**os.environ, "STAGE": stage, "REVIEWED_SHA": SHA,
                   "AUTHORIZED": "true", "EVENT_SHA": SHA,
                   "EVENT_REF": "refs/heads/review/lifecycle-authority-containment",
                   "EVENT_REPOSITORY": "Alan-VZ/universal-agent-control-plane",
                   "INITIAL_DIAGNOSTIC": "true"}
    result = subprocess.run([sys.executable, "-c", script], env=environment,
                            capture_output=True, text=True, check=False)
    assert (result.returncode == 0) is allowed


def test_initial_diagnostic_workflow_input_defaults_off() -> None:
    import yaml
    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())
    trigger = workflow.get("on", workflow.get(True))
    assert trigger["workflow_dispatch"]["inputs"]["initial_submission_diagnostic"]["default"] is False
    assert workflow["jobs"]["windows_acceptance"]["with"]["initial_submission_diagnostic"] == (
        "${{ inputs.initial_submission_diagnostic }}"
    )


def test_harness_source_contract_and_early_evidence_order_are_failure_closed() -> None:
    root = Path(__file__).resolve().parents[2]
    coordinator = (root / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1").read_text(
        encoding="utf-8")
    workflow = (root / ".github" / "workflows" / "windows-deployment-acceptance.yml").read_text(
        encoding="utf-8")

    approved = assertions.APPROVED_SOURCE
    assert approved in coordinator
    assert approved in workflow
    assert "git diff --exit-code '45e7d67ccd60909dc8bac25924b90845fb152c86'" not in coordinator
    assert "git diff --exit-code 45e7d67ccd60909dc8bac25924b90845fb152c86" not in workflow
    assert "ls-files --others --exclude-standard -- src" in coordinator
    assert "$PSVersionTable.PSVersion.ToString()" in workflow
    assert "(Get-Process -Id $PID).Path" in workflow

    execution = coordinator[coordinator.index("\ntry {\n    Test-UacpExecutionAdmission -ReviewedSha $ReviewedSha"):]
    admission = execution.index("Test-UacpExecutionAdmission -ReviewedSha $ReviewedSha")
    evidence_init = execution.index("Initialize-UacpEvidenceRoot -Path $EvidenceRoot")
    catalog = execution.index("$catalog = Invoke-UacpPython")
    context_guard = execution.index("if ($FixtureResult -ne 'success'")
    source_guard = execution.index("if ($Script:SourceContract.source_guard -ne 'pass')")
    credential = execution.index("New-UacpCredential -Role $role")
    ordinary_start = execution.index("Start-UacpService -Name UACPAuthority")
    reproduction_call = execution.index("Invoke-UacpFourCaseReproduction")
    install_creation = execution.index("New-UacpOwnedDirectory -Path $path")
    assert admission < evidence_init < catalog
    assert catalog < context_guard < source_guard
    assert source_guard < credential
    assert source_guard < ordinary_start
    assert source_guard < reproduction_call
    reproduction = coordinator[coordinator.index("function Invoke-UacpFourCaseReproduction {"):]
    assert "Start-UacpService -Name UACPAuthority" in reproduction.split("\ntry {\n", 1)[0]
    assert source_guard < install_creation
    assert "$Script:AdmissionPassed -and $Script:EvidenceInitialized" in coordinator
    assert "elseif (Test-Path -LiteralPath $EvidenceRoot)" not in coordinator
    assert "New-Item -ItemType Directory -Path $EvidenceRoot -Force" not in workflow


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["acceptance", "reproduction"])
@pytest.mark.parametrize("scenario", ["valid", "admission_denied", "source_mismatch"])
def test_actual_coordinator_guards_precede_provisioning_and_service_start(
    runtime: str, mode: str, scenario: str,
) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class UacpAcceptanceNative {
    static [void] Configure([string]$name,[string]$command) { }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Statements[0].Extent.Text -like 'Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$statements=@($main.Body.Statements)
$end=-1
for ($i=0; $i -lt $statements.Count; $i++) {
    if ($statements[$i].Extent.Text -like 'if ($Script:SourceContract.source_guard -ne*') { $end=$i; break }
}
if ($end -lt 0) { throw 'Source guard not found in coordinator execution' }
$prefix=($statements[0..$end] | ForEach-Object { $_.Extent.Text }) -join "`n"
$provision=@($statements | Where-Object { $_.Extent.Text -like 'foreach ($path in*New-UacpOwnedDirectory -Path $path*' })[0]
$branch=@($statements | Where-Object { $_.Extent.Text -like 'if ($FourCaseReproduction)*Invoke-UacpFourCaseReproduction*' })[0]
$diagnostic=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Invoke-UacpFourCaseReproduction'
})[0]
if ($null -eq $provision -or $null -eq $branch -or $null -eq $diagnostic) { throw 'Execution path missing' }
. ([scriptblock]::Create($diagnostic.Extent.Text))
$global:events=[System.Collections.Generic.List[string]]::new()
$Script:SourceContract=@{}; $Script:Rows=@{}; $Script:Identities=@{authority='service';consumer='consumer';unconfigured='other'}
$Script:ApprovedSourceRevision='approved'; $Script:RepositoryRoot=[System.IO.Path]::GetTempPath(); $Script:Nonce='fixture'
$Script:InstallRoot='install'; $Script:StateRoot='state'; $Script:BuildRoot='build'; $Script:ScratchRoot='scratch'
$Script:PlanRoot='plan'; $Script:Python='python'; $Script:HelperRoot='helper'
$EvidenceRoot='evidence'; $ReviewedSha='reviewed'; $FixtureResult='success'
$AuthorizeRunnerProvisioning=$true; $WhatIfPreference=$false
$FourCaseReproduction=($env:TEST_MODE -eq 'reproduction')
$env:RUNNER_TEMP=[System.IO.Path]::GetTempPath()
function Test-UacpExecutionAdmission {
    $global:events.Add('admission')
    if ($env:TEST_SCENARIO -eq 'admission_denied') { throw 'admission denied' }
}
function Initialize-UacpEvidenceRoot { }
function Test-Path { return $false }
function Get-Command { return @{Source='python'} }
function Invoke-UacpPython { return '[]' }
function git {
    $global:LASTEXITCODE=0
    if ($args -contains 'rev-parse') { return 'reviewed' }
    if ($args -contains 'diff' -and $env:TEST_SCENARIO -eq 'source_mismatch') { return 'M src/file.py' }
}
function New-UacpOwnedDirectory { $global:events.Add('provision') }
function Write-UacpJson { }
function Wait-UacpFourCaseReport { return @{phase='closed'} }
function Start-UacpService { $global:events.Add('service'); throw 'fixture service boundary' }
$failure=''
try {
    . ([scriptblock]::Create($prefix))
    . ([scriptblock]::Create($provision.Extent.Text))
    if ($FourCaseReproduction) {
        . ([scriptblock]::Create($branch.Clauses[0].Item2.Statements[0].Extent.Text))
    } else {
        $start=@($branch.ElseClause.FindAll({
            param($node)
            $node -is [System.Management.Automation.Language.CommandAst] -and
            $node.GetCommandName() -eq 'Start-UacpService' -and
            $node.Extent.Text -like '*UACPAuthority*'
        },$true))[0]
        if ($null -eq $start) { throw 'Acceptance service start missing' }
        . ([scriptblock]::Create($start.Extent.Text))
    }
} catch { $failure=$_.Exception.Message }
@{events=@($global:events);failure=$failure;source_guard=$Script:SourceContract.source_guard} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "TEST_MODE": mode, "TEST_SCENARIO": scenario},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    if scenario == "valid":
        assert evidence["source_guard"] == "pass"
        assert evidence["events"] == ["admission", "provision", "provision", "provision", "provision", "service"]
        assert "fixture service boundary" in evidence["failure"]
    else:
        assert evidence["events"] == ["admission"]
        assert evidence["failure"]


def _credential_launch_fixture(
    powershell_runtime: str, tmp_path: Path, *, actual_sid: str = "S-1-5-21-1001",
    observation_error: str = "", alive: bool = True, alive_error: str = "",
    terminate_error: str = "", thread_close_succeeded: bool = True,
    process_close_succeeded: bool = True,
) -> dict[str, Any]:
    def power_string(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    source = rf"""
$outcomes = New-Object UacpAcceptanceNative+ChildNativeOutcomes
$snapshot = New-Object UacpAcceptanceNative+Snapshot
$snapshot.sid = {power_string(actual_sid)}
$snapshot.pid = 424242
$snapshot.groups = @()
$snapshot.groupAttributes = @()
$snapshot.privileges = @()
$snapshot.privilegeStates = @()
$outcomes.observation = $snapshot
$outcomes.observationError = {power_string(observation_error) if observation_error else '$null'}
$outcomes.alive = ${str(alive).lower()}
$outcomes.aliveAfterTermination = $false
$outcomes.aliveError = {power_string(alive_error) if alive_error else '$null'}
$outcomes.terminateError = {power_string(terminate_error) if terminate_error else '$null'}
$outcomes.threadCloseSucceeded = ${str(thread_close_succeeded).lower()}
$outcomes.processCloseSucceeded = ${str(process_close_succeeded).lower()}
$result = [UacpAcceptanceNative]::ExerciseCredentialLaunch(
    $outcomes, 'S-1-5-21-1001')
$cleanupErrors = @()
$originalMessage = $null
$originalType = $null
$originalText = $null
$errorType = $null
$errorMessage = $null
$tokenSid = $null
if ($result.child -and $result.child.token) {{
    $tokenSid = $result.child.token.sid
}}
if ($result.error) {{
    $errorType = $result.error.GetType().FullName
    $errorMessage = $result.error.Message
    if ($result.error.InnerException) {{
        $originalMessage = $result.error.InnerException.Message
        $originalType = $result.error.InnerException.GetType().FullName
        $originalText = $result.error.InnerException.ToString()
    }}
    $cleanupErrors = @($result.error.CleanupErrors)
}}
@{{
    error_type = $errorType
    error_message = $errorMessage
    original_message = $originalMessage
    original_type = $originalType
    original_text = $originalText
    cleanup_errors = $cleanupErrors
    pid = $result.child.pid
    token_sid = $tokenSid
    cleanup = $result.child.CleanupState
    observe_calls = $outcomes.observeCalls
    alive_calls = $outcomes.aliveCalls
    terminate_calls = $outcomes.terminateCalls
    thread_close_calls = $outcomes.threadCloseCalls
    process_close_calls = $outcomes.processCloseCalls
    resume_calls = $outcomes.resumeCalls
}} | ConvertTo-Json -Depth 10 -Compress |
    Set-Content -LiteralPath (Join-Path $EvidenceRoot 'credential-launch-fixture.json') -Encoding utf8
"""
    result = run_powershell_helpers(
        powershell_runtime, tmp_path, source, initialize_native=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(
        (tmp_path / "credential-launch-fixture.json").read_text(encoding="utf-8-sig"),
    )


def test_credential_launch_fixture_resumes_only_verified_suspended_child(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = _credential_launch_fixture(powershell_runtime, tmp_path)

    assert result["error_type"] is None
    assert result["pid"] == 424242
    assert result["token_sid"] == "S-1-5-21-1001"
    assert result["observe_calls"] == 1
    assert result["resume_calls"] == 1
    assert result["terminate_calls"] == 0
    assert result["cleanup"]["launchFailed"] is False


@pytest.mark.parametrize(
    ("actual_sid", "observation_error", "message"),
    [
        ("S-1-5-21-9999", "", "identity mismatch"),
        ("S-1-5-21-1001", "token observation unavailable", "token observation unavailable"),
    ],
)
def test_credential_launch_fixture_failed_verification_never_resumes(
    powershell_runtime: str, tmp_path: Path, actual_sid: str,
    observation_error: str, message: str,
) -> None:
    result = _credential_launch_fixture(
        powershell_runtime, tmp_path, actual_sid=actual_sid,
        observation_error=observation_error,
    )

    assert message in result["original_message"]
    assert result["resume_calls"] == 0
    assert result["observe_calls"] == 1
    assert result["pid"] == 424242
    assert result["cleanup"]["launchFailed"] is True


def test_credential_launch_fixture_retains_child_when_termination_fails(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = _credential_launch_fixture(
        powershell_runtime, tmp_path,
        actual_sid="S-1-5-21-9999",
        terminate_error="injected termination failure",
    )

    assert result["original_message"] == "Suspended credential child identity mismatch"
    assert any("TerminateProcess: injected termination failure" in error
               for error in result["cleanup_errors"])
    assert result["resume_calls"] == 0
    assert result["terminate_calls"] == 1
    assert result["process_close_calls"] == 0
    assert result["cleanup"]["pid"] == 424242
    assert result["cleanup"]["processHandleRetained"] is True
    assert result["cleanup"]["surviving"] is True
    assert result["cleanup"]["terminationSucceeded"] is False


def test_credential_launch_fixture_retains_child_when_liveness_query_fails(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = _credential_launch_fixture(
        powershell_runtime, tmp_path,
        actual_sid="S-1-5-21-9999",
        alive_error="injected liveness query failure",
    )

    assert result["original_message"] == "Suspended credential child identity mismatch"
    assert any("Alive: injected liveness query failure" in error
               for error in result["cleanup_errors"])
    assert result["resume_calls"] == 0
    assert result["terminate_calls"] == 0
    assert result["process_close_calls"] == 0
    assert result["cleanup"]["processHandleRetained"] is True
    assert result["cleanup"]["survivalUnknown"] is True


def test_credential_launch_fixture_does_not_clear_failed_close_handles(
    powershell_runtime: str, tmp_path: Path,
) -> None:
    result = _credential_launch_fixture(
        powershell_runtime, tmp_path,
        actual_sid="S-1-5-21-9999",
        alive=False,
        thread_close_succeeded=False,
        process_close_succeeded=False,
    )

    assert result["original_message"] == "Suspended credential child identity mismatch"
    assert len(result["cleanup_errors"]) == 2
    assert any("CloseHandle(thread)" in error for error in result["cleanup_errors"])
    assert any("CloseHandle(process)" in error for error in result["cleanup_errors"])
    assert result["resume_calls"] == 0
    assert result["thread_close_calls"] == 1
    assert result["process_close_calls"] == 1
    assert result["cleanup"]["threadHandleRetained"] is True
    assert result["cleanup"]["processHandleRetained"] is True
    assert result["cleanup"]["threadCloseSucceeded"] is False
    assert result["cleanup"]["processCloseSucceeded"] is False


def test_credential_launcher_contract_preserves_flags_without_native_dispatch() -> None:
    coordinator = (
        Path(__file__).resolve().parents[2] /
        "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    ).read_text(encoding="utf-8")

    assert "static extern bool CreateProcessWithLogonW(" in coordinator
    assert "static extern bool LogonUserW(" not in coordinator
    assert 'CreateProcessWithLogonW(user,".",password,0,executable,' in coordinator
    assert "0x08000404" in coordinator
    assert "env,directory,ref startup" in coordinator
    assert 'startup.desktop=""' in coordinator
    assert "LOGON_WITH_PROFILE" not in coordinator
    assert "CreateEnvironmentBlock" not in coordinator
    assert "0x60008" in coordinator
    assert "0x1000" in coordinator
    assert "0x8" in coordinator
