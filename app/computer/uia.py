"""Windows 11 UI Automation (Accessibility Tree) extractor.

Uses built-in Windows .NET UIAutomationClient via PowerShell so zero extra native
packages are required. Extracts real control names (buttons, inputs, tabs, menus,
links, list items) and exact screen coordinates from the foreground window.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys

from app.agents.schemas import UIElement

logger = logging.getLogger("skypilot.computer.uia")

_UIA_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$maxItems = __MAX_ITEMS__
$root = [System.Windows.Automation.AutomationElement]::FocusedElement
if (-not $root) { Write-Output '[]'; exit 0 }

# Walk up to top-level window of focused control
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$win = $root
$depth = 0
while ($win -and $depth -lt 10) {
    $parent = $walker.GetParent($win)
    if (-not $parent -or $parent -eq [System.Windows.Automation.AutomationElement]::RootElement) { break }
    $win = $parent
    $depth++
}

$interactiveTypes = @(
    [System.Windows.Automation.ControlType]::Button,
    [System.Windows.Automation.ControlType]::Edit,
    [System.Windows.Automation.ControlType]::Document,
    [System.Windows.Automation.ControlType]::Hyperlink,
    [System.Windows.Automation.ControlType]::MenuItem,
    [System.Windows.Automation.ControlType]::TabItem,
    [System.Windows.Automation.ControlType]::CheckBox,
    [System.Windows.Automation.ControlType]::RadioButton,
    [System.Windows.Automation.ControlType]::ComboBox,
    [System.Windows.Automation.ControlType]::ListItem,
    [System.Windows.Automation.ControlType]::TreeItem
)

$conds = $interactiveTypes | ForEach-Object {
    New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, $_)
}
$orCond = New-Object System.Windows.Automation.OrCondition($conds)
$nodes = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, $orCond)

$results = New-Object System.Collections.Generic.List[object]
foreach ($el in $nodes) {
    if ($results.Count -ge $maxItems) { break }
    $cur = $el.Current
    if ($cur.IsOffscreen -or -not $cur.IsEnabled) { continue }
    $rect = $cur.BoundingRectangle
    if ([double]::IsInfinity($rect.Width) -or [double]::IsInfinity($rect.Height)) { continue }
    $w = [int][Math]::Round($rect.Width)
    $h = [int][Math]::Round($rect.Height)
    if ($w -lt 8 -or $h -lt 8 -or $w -gt 3000 -or $h -gt 2000) { continue }

    $name = ($cur.Name + '').Trim()
    $kind = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', '').ToLower()
    if (-not $name -and $kind -notin @('edit', 'document', 'combobox')) { continue }

    $results.Add([pscustomobject]@{
        kind = $kind
        label = if ($name.Length -gt 80) { $name.Substring(0, 80) } else { $name }
        x = [int][Math]::Round($rect.X)
        y = [int][Math]::Round($rect.Y)
        width = $w
        height = $h
    }) | Out-Null
}

ConvertTo-Json -InputObject $results -Compress -Depth 3
"""


def parse_uia_json(raw: str, *, offset_x: int = 0, offset_y: int = 0) -> list[UIElement]:
    """Parse JSON emitted by the UI Automation script into typed UIElements."""
    text = raw.strip()
    if not text:
        return []
    start = text.find("[")
    if start == -1:
        return []
    try:
        items = json.loads(text[start:])
    except json.JSONDecodeError as exc:
        logger.debug("Failed to parse UIA JSON: %s", exc)
        return []
    if not isinstance(items, list):
        return []

    elements: list[UIElement] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            x = int(item.get("x", 0)) - offset_x
            y = int(item.get("y", 0)) - offset_y
            w = int(item.get("width", 0))
            h = int(item.get("height", 0))
            if w <= 0 or h <= 0:
                continue
            elements.append(
                UIElement(
                    kind=str(item.get("kind", "control")),
                    label=str(item.get("label", "")).strip(),
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    confidence=0.95,
                    source="uia",
                )
            )
        except (TypeError, ValueError):
            continue
    return elements


def get_active_window_elements(
    *,
    max_items: int = 45,
    timeout_sec: float = 4.0,
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[UIElement]:
    """Query the Windows 11 UI Automation tree for interactive controls on the active window."""
    if sys.platform != "win32":
        return []
    script = _UIA_SCRIPT.replace("__MAX_ITEMS__", str(max(5, int(max_items))))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            creationflags=creationflags,
        )
        if proc.returncode != 0:
            logger.debug("UIA query returned %s: %s", proc.returncode, proc.stderr[:200])
            return []
        return parse_uia_json(proc.stdout, offset_x=offset_x, offset_y=offset_y)
    except subprocess.TimeoutExpired:
        logger.debug("UIA query timed out after %.1fs", timeout_sec)
        return []
    except Exception as exc:
        logger.debug("UIA query failed: %s", exc)
        return []
