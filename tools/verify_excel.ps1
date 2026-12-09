# Recalculates the workbook in real Excel, saves the computed values, and tests it.
# Run from the project root:  powershell -ExecutionPolicy Bypass -File tools\verify_excel.ps1
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$path = Join-Path $root 'excel\NorthStar_LP_Model.xlsx'
$info = Get-Content (Join-Path $root 'excel\build_info.json') -Raw | ConvertFrom-Json
$overall = $info.overall_cell.Replace('$', '').Split('!')
$makeCell = $info.make_cell.Split('!')

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
$failures = 0
$records = New-Object System.Collections.ArrayList
function Report($name, $ok, $detail) {
    $status = 'FAIL'
    if ($ok) { $status = 'PASS' } else { $script:failures++ }
    [void]$script:records.Add([pscustomobject]@{ test = $name; result = $status; detail = "$detail" })
    Write-Output ("{0,-58} {1}  {2}" -f $name, $status, $detail)
}
try {
    $wb = $xl.Workbooks.Open($path)
    $xl.CalculateFull()
    $checks = $wb.Worksheets.Item($overall[0])
    $cost = $wb.Worksheets.Item('Cost')
    $inputs = $wb.Worksheets.Item('Inputs')
    $vars = $wb.Worksheets.Item($makeCell[0])

    $status = $checks.Range($overall[1]).Value2
    $total = $cost.Range('B10').Value2
    Report 'Workbook passes all its own checks' ($status -eq 'ALL PASS') $status
    Report 'Excel total cost equals the HiGHS objective' ([math]::Abs($total - $info.objective) -lt 0.01) ("Excel {0:N4}, HiGHS {1:N4}" -f $total, $info.objective)

    # Count formula errors across the model sheets.
    $errors = 0
    foreach ($name in 'Guide','Assumptions','Inputs','Arrivals','Constraints','Cost','Checks','Results','Duality','Sensitivity','Envelope','Simplex','MILP','Baseline','Integrated','Late_Delivery','Stochastic','Hand_Example') {
        $sheet = $wb.Worksheets.Item($name)
        try {
            $found = $sheet.UsedRange.SpecialCells(-4123, 16)  # formulas that give errors
            $errors += $found.Count
        } catch { }
    }
    Report 'No formula errors' ($errors -eq 0) "$errors errors"
    $dualCell = $info.duality_cell.Replace('$', '').Split('!')
    $strong = $wb.Worksheets.Item($dualCell[0]).Range($dualCell[1]).Value2
    Report 'Dual objective terms equal the live primal cost' ($strong -eq 'YES') $strong

    # Save the good state now, so later tests can't affect it.
    $wb.Save()

    # Does the workbook notice when something is wrong?
    $original = $vars.Range($makeCell[1]).Value2
    $vars.Range($makeCell[1]).Value2 = $original + 500
    $xl.Calculate()
    $status = $checks.Range($overall[1]).Value2
    Report 'Adding 500 cases of production makes the checks fail' ($status -eq 'CHECK FAILED') $status
    $vars.Range($makeCell[1]).Value2 = $original

    $inputs.Range('B4').Value2 = 1.5
    $xl.Calculate()
    $h = $inputs.Range('B10').Value2
    Report 'Changing C to 1.5 flows through to line hours' ([math]::Abs($h - 13.0612) -lt 0.001) ("P1 hours {0:N4}" -f $h)
    $inputs.Range('B4').Value2 = 1.75
    $xl.Calculate()
    $status = $checks.Range($overall[1]).Value2
    Report 'Restoring the values returns to all checks passing' ($status -eq 'ALL PASS') $status

    # Try Excel's own Solver on the small example.
    $hand = $wb.Worksheets.Item('Hand_Example')
    $solverPath = Join-Path $xl.LibraryPath 'SOLVER\SOLVER.XLAM'
    $solved = $false
    if (Test-Path $solverPath) {
        try {
            $solverBook = $xl.Workbooks.Open($solverPath)
            $xl.Run("'$($solverBook.Name)'!Auto_Open") | Out-Null
            $hand.Activate()
            $s = "'$($solverBook.Name)'!"
            $xl.Run($s + 'SolverReset') | Out-Null
            $xl.Run($s + 'SolverOk', '$E$21', 2, 0, '$E$7:$H$12', 2) | Out-Null
            $xl.Run($s + 'SolverAdd', '$E$15:$H$17', 2, '0') | Out-Null
            $xl.Run($s + 'SolverAdd', '$E$18:$H$18', 3, '0') | Out-Null
            $xl.Run($s + 'SolverAdd', '$E$19', 3, '0') | Out-Null
            $xl.Run($s + 'SolverAdd', '$H$8:$H$9', 2, '0') | Out-Null
            $xl.Run($s + 'SolverOptions', [Type]::Missing) | Out-Null
            $code = $xl.Run($s + 'SolverSolve', $true)
            $xl.Run($s + 'SolverFinish', 1) | Out-Null
            $answer = $hand.Range('E21').Value2
            $solved = $true
            Report "Excel Solver solves the hand example (code $code)" ([math]::Abs($answer - 1120) -lt 0.001) ("answer {0:N4}, worked answer 1,120.00" -f $answer)
            $wb.Save()
            $solverBook.Close($false)
        } catch {
            Write-Output "Excel Solver could not be run automatically: $($_.Exception.Message)"
        }
    } else {
        Write-Output "Solver add-in not found at $solverPath"
    }
    if (-not $solved) {
        Write-Output 'Excel Solver test: NOT RUN'
        [void]$records.Add([pscustomobject]@{ test = 'Excel Solver solves the hand example'; result = 'NOT RUN'; detail = 'Solver could not be started automatically' })
    }
    $wb.Close($false)
} finally {
    $xl.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($xl) | Out-Null
}
$records | Export-Csv -Path (Join-Path $root 'excel\verification_results.csv') -NoTypeInformation -Encoding UTF8
Write-Output "Failures: $failures"
exit $failures
