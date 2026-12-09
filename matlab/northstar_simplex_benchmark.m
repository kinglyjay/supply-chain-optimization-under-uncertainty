function northstar_simplex_benchmark(folder)
%NORTHSTAR_SIMPLEX_BENCHMARK Solve the exported NorthStar LPs in MATLAB.
%   Reads <case>_A.csv, _b.csv, _c.csv and _senses.csv from folder, then writes
%   <case>_x.csv, <case>_y.csv and matlab_summary.csv.
%
%   Uses linprog if the Optimization Toolbox is installed. Otherwise it uses
%   revised_simplex below, a separate two-phase implementation using MATLAB's
%   own linear algebra, with Bland's rule throughout. Either way, the answer is
%   then checked here using only the LP's data and optimality conditions.
%
%   Senses are -1 for <=, 0 for =, and 1 for >=.

cases = strtrim(string(splitlines(fileread(fullfile(folder, 'cases.txt')))));
cases = cases(cases ~= "");
rows = {};
for k = 1:numel(cases)
    name = cases(k);
    A = readmatrix(fullfile(folder, name + "_A.csv"));
    b = readmatrix(fullfile(folder, name + "_b.csv"));
    c = readmatrix(fullfile(folder, name + "_c.csv"));
    s = readmatrix(fullfile(folder, name + "_senses.csv"));
    constant = readmatrix(fullfile(folder, name + "_constant.csv"));
    b = b(:); c = c(:); s = s(:);

    useLinprog = exist('linprog', 'file') == 2;
    start = tic;
    if useLinprog
        [x, y, status, iterations] = solve_with_linprog(A, b, c, s);
        method = "linprog";
    else
        [x, y, status, iterations] = revised_simplex(A, b, c, s);
        method = "MATLAB revised simplex";
    end
    seconds = toc(start);

    objective = NaN; primalError = NaN; dualError = NaN; gap = NaN; slackness = NaN;
    if status == "optimal"
        objective = c' * x + constant;
        activity = A * x;
        primalError = max([0; max(activity(s == -1) - b(s == -1), 0); max(b(s == 1) - activity(s == 1), 0); abs(activity(s == 0) - b(s == 0)); max(-x, 0)]);
        reduced = c - A' * y;
        dualError = max([0; max(-reduced, 0); max(y(s == -1), 0); max(-y(s == 1), 0)]);
        gap = abs(c' * x - b' * y);
        slackness = max([0; abs(reduced .* x); abs(y .* (activity - b))]);
        writematrix(x, fullfile(folder, name + "_x.csv"));
        writematrix(y, fullfile(folder, name + "_y.csv"));
    end
    rows(end + 1, :) = {name, method, status, objective, iterations, seconds, primalError, dualError, gap, slackness}; %#ok<AGROW>
end
results = cell2table(rows, 'VariableNames', {'case', 'method', 'status', 'objective', 'iterations', 'seconds', 'primal_error', 'dual_error', 'duality_gap', 'slackness'});
writetable(results, fullfile(folder, 'matlab_summary.csv'));
disp(results);
end


function [x, y, status, iterations] = solve_with_linprog(A, b, c, s)
% Runs only if the Optimization Toolbox is installed. Not tested on the machine this was written on.
options = optimoptions('linprog', 'Display', 'none');
[x, ~, flag, output, lambda] = linprog(c, A(s == -1, :) - 2 * 0, b(s == -1), A(s == 0, :), b(s == 0), zeros(size(c)), [], options);
if any(s == 1)
    G = [A(s == -1, :); -A(s == 1, :)];
    h = [b(s == -1); -b(s == 1)];
    [x, ~, flag, output, lambda] = linprog(c, G, h, A(s == 0, :), b(s == 0), zeros(size(c)), [], options);
end
iterations = output.iterations;
y = zeros(size(b));
if flag == 1
    status = "optimal";
    upper = find(s == -1); lower = find(s == 1); equal = find(s == 0);
    y(upper) = -lambda.ineqlin(1:numel(upper));
    y(lower) = lambda.ineqlin(numel(upper) + 1:end);
    y(equal) = -lambda.eqlin;
elseif flag == -2
    status = "infeasible";
else
    status = "other";
end
end


function [x, y, status, iterations] = revised_simplex(A, b, c, s)
[m, n] = size(A);
flip = b < 0;
A(flip, :) = -A(flip, :);
b(flip) = -b(flip);
s(flip) = -s(flip);

% Standard form: a slack (+1) on <=, a surplus (-1) on >=.
inequality = find(s ~= 0);
extra = zeros(m, numel(inequality));
basis = zeros(m, 1);
for k = 1:numel(inequality)
    i = inequality(k);
    extra(i, k) = -s(i);
    if s(i) == -1
        basis(i) = n + k;
    end
end
Astd = [A extra];
cstd = [c; zeros(numel(inequality), 1)];
nstd = size(Astd, 2);

% Phase I: an artificial on each row with no ready basic variable.
needs = find(basis == 0);
art = zeros(m, numel(needs));
for k = 1:numel(needs)
    art(needs(k), k) = 1;
    basis(needs(k)) = nstd + k;
end
Afull = [Astd art];
iterations = 0;
keep = (1:m)';
x = zeros(n, 1); y = zeros(m, 1);
if ~isempty(needs)
    cPhase1 = [zeros(nstd, 1); ones(numel(needs), 1)];
    [basis, count, ~] = iterate(Afull, b, cPhase1, basis, 1:size(Afull, 2));
    iterations = iterations + count;
    if cPhase1(basis)' * (Afull(:, basis) \ b) > 1e-7
        status = "infeasible";
        return
    end
    % Drive any artificial still basic at zero out of the basis, or drop its redundant row.
    p = 1;
    while p <= numel(basis)
        if basis(p) <= nstd
            p = p + 1;
            continue
        end
        e = zeros(numel(basis), 1); e(p) = 1;
        rowOfInverse = Afull(keep, basis)' \ e;
        pivots = rowOfInverse' * Astd(keep, :);
        pivots(basis(basis <= nstd)) = 0;
        [largest, entering] = max(abs(pivots));
        if largest > 1e-7
            basis(p) = entering;
            p = p + 1;
        else
            keep(p) = [];
            basis(p) = [];
        end
    end
end

% Phase II.
Afinal = Astd(keep, :);
bfinal = b(keep);
[basis, count, unbounded] = iterate(Afinal, bfinal, cstd, basis, 1:nstd);
iterations = iterations + count;
if unbounded
    status = "unbounded";
    return
end
z = zeros(nstd, 1);
z(basis) = Afinal(:, basis) \ bfinal;
x = z(1:n);
y(keep) = Afinal(:, basis)' \ cstd(basis);
y(flip) = -y(flip);
status = "optimal";
end


function [basis, count, unbounded] = iterate(A, b, c, basis, allowed)
count = 0;
unbounded = false;
while true
    B = A(:, basis);
    xB = B \ b;
    y = B' \ c(basis);
    reduced = c - A' * y;
    reduced(basis) = 0;
    entering = allowed(find(reduced(allowed) < -1e-9, 1));  % Bland: lowest index
    if isempty(entering)
        return
    end
    d = B \ A(:, entering);
    positive = find(d > 1e-9);
    if isempty(positive)
        unbounded = true;
        return
    end
    ratios = max(xB(positive), 0) ./ d(positive);
    theta = min(ratios);
    ties = positive(ratios <= theta + 1e-9);
    [~, choice] = min(basis(ties));  % Bland: lowest variable index among ties
    basis(ties(choice)) = entering;
    count = count + 1;
end
end
