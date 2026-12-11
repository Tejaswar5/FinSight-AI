import React, { useCallback, useEffect, useState } from 'react';
import financeHero from './assets/finance-hero.png';

const TOKEN_KEY = 'finsight.access_token';
const navItems = [
  { label: 'Overview', icon: '◫', group: 'Workspace' },
  { label: 'Account security', icon: '◇', group: 'Workspace' },
  { label: 'Forecasting', icon: '⌁', group: 'Premium' },
  { label: 'ML Studio', icon: '∿', group: 'Premium' },
  { label: 'AI Operations', icon: '✧', group: 'Premium' },
  { label: 'Scenarios', icon: '◇', group: 'Premium' },
  { label: 'Documents & AI', icon: '✧', group: 'Premium' },
  { label: 'Reports', icon: '▤', group: 'Premium' },
];

async function api(path, token, options = {}) {
  const headers = new Headers(options.headers || {});
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(path, { ...options, headers });
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = payload && typeof payload === 'object' ? payload.detail : null;
    const message = Array.isArray(detail)
      ? detail.map((issue) => {
        const location = Array.isArray(issue?.loc) ? issue.loc.slice(1).join('.') : '';
        const description = typeof issue?.msg === 'string' ? issue.msg : 'Invalid request';
        return location ? `${location}: ${description}` : description;
      }).join('; ')
      : typeof detail === 'string' ? detail : `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return payload;
}

function currency(value, code = 'INR') {
  const amount = Number(value || 0);
  try {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency: code === 'MIXED' ? 'INR' : code, maximumFractionDigits: 0 }).format(amount);
  } catch {
    return `${code} ${amount.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
  }
}

function initials(name = '') {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || 'F';
}

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) || '');
  const [user, setUser] = useState(null);
  const [bootstrapRequired, setBootstrapRequired] = useState(false);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState('Overview');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [authMode, setAuthMode] = useState('login');
  const [showPasswordChange, setShowPasswordChange] = useState(false);

  const logout = useCallback(() => {
    const activeToken = token;
    if (activeToken) api('/api/auth/logout', activeToken, { method: 'POST' }).catch(() => {});
    sessionStorage.removeItem(TOKEN_KEY);
    setToken('');
    setUser(null);
    setPage('Overview');
  }, [token]);

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        if (token) {
          const me = await api('/api/auth/me', token);
          if (mounted) setUser(me);
        } else {
          const status = await api('/api/auth/bootstrap-status');
          if (mounted) {
            setBootstrapRequired(status.needs_admin_setup);
            setAuthMode(status.needs_admin_setup ? 'bootstrap' : 'login');
          }
        }
      } catch (err) {
        if (mounted) {
          sessionStorage.removeItem(TOKEN_KEY);
          setToken('');
          setUser(null);
          setError(err.message);
        }
      } finally {
        if (mounted) setLoading(false);
      }
    })();
    return () => { mounted = false; };
  }, [token]);

  async function completeAuth(payload) {
    sessionStorage.setItem(TOKEN_KEY, payload.access_token);
    setToken(payload.access_token);
    setUser(payload.user);
    setBootstrapRequired(false);
    setAuthMode('login');
    setPage('Overview');
    setError('');
  }

  const canAdmin = user?.role === 'admin';

  if (loading) return <div className="boot-screen"><div className="brand-mark">F</div><span>Preparing your workspace…</span></div>;
  if (!token || !user) return <AuthScreen mode={authMode} setMode={setAuthMode} bootstrapRequired={bootstrapRequired} onAuth={completeAuth} initialError={error} />;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-lockup"><div className="brand-mark">F</div><div><strong>FinSight <em>AI</em></strong><small>ENTERPRISE 3.1</small></div></div>
        <div className="workspace-chip"><span className="workspace-dot" /> {user.role === 'admin' ? 'ADMIN WORKSPACE' : 'FINANCE WORKSPACE'}</div>
        <nav className="side-nav" aria-label="Main navigation">
          <div className="nav-label">WORKSPACE</div>
          {navItems.map((item) => {
            return <button key={item.label} className={`nav-item ${page === item.label ? 'active' : ''}`} onClick={() => { setPage(item.label); setError(''); }}>
              <span className="nav-icon">{item.icon}</span><span>{item.label}</span>
            </button>;
          })}
          {canAdmin && <><div className="nav-label admin-label">ADMINISTRATION</div><button className={`nav-item ${page === 'Admin' ? 'active' : ''}`} onClick={() => setPage('Admin')}><span className="nav-icon">⚙</span><span>User & access control</span></button></>}
        </nav>
        <div className="sidebar-bottom">
          <div className="plan-card access-card"><div className="plan-card-top access-card-top"><span>{canAdmin ? 'ADMINISTRATOR' : 'WORKSPACE ACCESS'}</span><span className="plan-pill access-pill">{canAdmin ? 'ADMIN' : 'FULL ACCESS'}</span></div><p>{canAdmin ? 'You manage this workspace.' : 'All workspace features are available to you.'}</p></div>
          <div className="profile-row"><div className="avatar">{initials(user.full_name)}</div><div className="profile-copy"><strong>{user.full_name}</strong><small>{user.email}</small></div><button type="button" className="password-btn" onClick={() => setShowPasswordChange(true)} title="Change password" aria-label="Change password">⌁</button><button type="button" className="logout-btn" onClick={logout} title="Sign out" aria-label="Sign out">↗</button></div>
        </div>
      </aside>
      <main className="main-panel">
        <header className="topbar"><div><span className="topbar-overline">FINANCIAL INTELLIGENCE / </span><strong>{page}</strong></div><div className="topbar-right"><span className="secure-status"><i /> Secure workspace</span><span className="topbar-role">{canAdmin ? 'ADMIN' : 'FULL ACCESS'}</span><button type="button" className="top-avatar top-avatar-action" onClick={() => setShowPasswordChange(true)} title="Change password" aria-label="Change password">{initials(user.full_name)}</button></div></header>
        <div className="page-content">
          {error && <div className="alert alert-error" role="alert"><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
          {notice && <div className="alert alert-success" role="status"><span>{notice}</span><button onClick={() => setNotice('')} aria-label="Dismiss message">×</button></div>}
          {page === 'Overview' && <OverviewPage token={token} user={user} setPage={setPage} setNotice={setNotice} setError={setError} />}
          {page === 'Account security' && <AccountSecurityPage token={token} />}
          {page === 'Forecasting' && <ForecastPage token={token} />}
          {page === 'ML Studio' && <MLStudioPage token={token} />}
          {page === 'AI Operations' && <AdvancedAIPage token={token} />}
          {page === 'Scenarios' && <ScenarioPage token={token} />}
          {page === 'Documents & AI' && <DocumentsPage token={token} />}
          {page === 'Reports' && <ReportsPage token={token} />}
          {page === 'Admin' && canAdmin && <AdminPage token={token} user={user} setNotice={setNotice} setError={setError} />}
          <footer className="app-footer"><span>FINSIGHT AI ENTERPRISE 3.1</span><span>EXPLAINABLE ANALYTICS · ROLE-BASED ACCESS · LOCAL-FIRST DATA</span></footer>
        </div>
      </main>
      {showPasswordChange && <PasswordChangeModal token={token} onClose={() => setShowPasswordChange(false)} onChanged={() => { setError('Password changed successfully. Sign in again using your new password.'); logout(); }} />}
    </div>
  );
}

function PasswordChangeModal({ token, onClose, onChanged }) {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    setError('');
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }
    setBusy(true);
    try {
      await api('/api/auth/password', token, {
        method: 'POST',
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="password-modal" role="dialog" aria-modal="true" aria-labelledby="password-modal-title">
      <div className="section-heading"><div><span className="eyebrow">ACCOUNT SECURITY</span><h2 id="password-modal-title">Change password</h2></div><button type="button" className="btn btn-quiet" onClick={onClose} aria-label="Close password dialog">×</button></div>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      <form className="password-change-form" onSubmit={submit}>
        <label>Current password<input type="password" autoComplete="current-password" required maxLength="128" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label>
        <label>New password<input type="password" autoComplete="new-password" required minLength="12" maxLength="128" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /><small>At least 12 characters with upper/lower-case letters, a number and a symbol.</small></label>
        <label>Confirm new password<input type="password" autoComplete="new-password" required minLength="12" maxLength="128" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} /></label>
        <div className="button-row"><button type="button" className="btn btn-quiet" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy}>{busy ? 'Updating…' : 'Update password'}</button></div>
      </form>
      <p className="forecast-warning">Changing your password signs out all active sessions. Sign in again after the update.</p>
    </section>
  </div>;
}

function AccountSecurityPage({ token }) {
  const [status, setStatus] = useState(null);
  const [currentPassword, setCurrentPassword] = useState('');
  const [recoveryEmail, setRecoveryEmail] = useState('');
  const [challengeId, setChallengeId] = useState('');
  const [otp, setOtp] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    try {
      setStatus(await api('/api/auth/recovery-email', token));
    } catch (err) {
      setError(err.message);
    }
  }, [token]);
  useEffect(() => { load(); }, [load]);

  async function beginChange(event) {
    event.preventDefault();
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api('/api/auth/recovery-email', token, {
        method: 'POST',
        body: JSON.stringify({ current_password: currentPassword, recovery_email: recoveryEmail }),
      });
      setChallengeId(result.challenge_id);
      setOtp('');
      setNotice('Enter the verification code sent to your new recovery address.');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function verifyChange(event) {
    event.preventDefault();
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api('/api/auth/recovery-email/verify', token, {
        method: 'POST',
        body: JSON.stringify({ challenge_id: challengeId, code: otp }),
      });
      setStatus({ verified: result.verified, masked_email: result.masked_email });
      setChallengeId('');
      setOtp('');
      setCurrentPassword('');
      setRecoveryEmail('');
      setNotice(result.message);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function resendCode() {
    setBusy(true); setError('');
    try {
      const result = await api('/api/auth/otp/resend', token, {
        method: 'POST',
        body: JSON.stringify({ challenge_id: challengeId }),
      });
      setNotice(result.message);
      setOtp('');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <>
    <PageHeader eyebrow="ACCOUNT & PRIVACY" title="Account security" subtitle="Manage the verified address used for account recovery. Changes require your current password and an email verification code." />
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {notice && <div className="alert alert-success" role="status">{notice}</div>}
    <section className="surface account-security-panel">
      <div className="section-heading">
        <div><span className="eyebrow">RECOVERY CHANNEL</span><h2>Verified recovery email</h2><p>A separate, verified address lets you recover access if you forget your sign-in email or password.</p></div>
        <span className={`tag ${status?.verified ? 'tag-verified' : ''}`}>{status?.verified ? 'VERIFIED' : 'NOT SET'}</span>
      </div>
      <div className="recovery-status">
        <span className={`recovery-status-icon ${status?.verified ? 'verified' : ''}`}>{status?.verified ? '✓' : '◇'}</span>
        <div><strong>{status?.verified ? status.masked_email : 'No verified recovery address'}</strong><small>{status?.verified ? 'Only you can see this masked address.' : 'Add an address you can access independently of your sign-in email.'}</small></div>
      </div>
      {challengeId ? <form className="recovery-change-form" onSubmit={verifyChange}>
        <label>Verification code<input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength="6" maxLength="6" value={otp} onChange={(event) => setOtp(event.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="000000" /></label>
        <div className="button-row"><button type="submit" className="btn btn-primary" disabled={busy || otp.length !== 6}>{busy ? 'Verifying…' : 'Verify recovery email →'}</button><button type="button" className="btn btn-secondary" disabled={busy} onClick={resendCode}>Resend code</button></div>
      </form> : <form className="recovery-change-form" onSubmit={beginChange}>
        <label>Current password<input type="password" autoComplete="current-password" required maxLength="128" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label>
        <label>New recovery email<input type="email" autoComplete="email" required maxLength="320" value={recoveryEmail} onChange={(event) => setRecoveryEmail(event.target.value)} placeholder="recovery@company.com" /></label>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Sending code…' : status?.verified ? 'Change recovery email →' : 'Add recovery email →'}</button>
      </form>}
      <p className="forecast-warning">We will notify your sign-in and previous recovery addresses after a successful change. Recovery email updates only take effect after verification.</p>
    </section>
  </>;
}

function AuthScreen({ mode, setMode, bootstrapRequired, onAuth, initialError }) {
  const [email, setEmail] = useState('');
  const [recoveryEmail, setRecoveryEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [bootstrapSecret, setBootstrapSecret] = useState('');
  const [challengeId, setChallengeId] = useState('');
  const [otp, setOtp] = useState('');
  const [proofToken, setProofToken] = useState('');
  const [recoveredEmails, setRecoveredEmails] = useState([]);
  const [emailRevealed, setEmailRevealed] = useState(false);
  const [step, setStep] = useState('credentials');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(initialError || '');
  const [notice, setNotice] = useState('');

  const isBootstrap = mode === 'bootstrap';
  const isRegister = mode === 'register';
  const isForgotPassword = mode === 'forgot-password';
  const isForgotEmail = mode === 'forgot-email';
  const isRecovery = isForgotPassword || isForgotEmail;
  const isOTP = step === 'otp' && !isBootstrap;

  async function submit(event) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      if (mode === 'bootstrap') {
        const payload = await api('/api/auth/bootstrap', null, { method: 'POST', body: JSON.stringify({ email, full_name: fullName, password, bootstrap_secret: bootstrapSecret }) });
        onAuth(payload);
      } else {
        const endpoint = mode === 'register' ? '/api/auth/register' : '/api/auth/login';
        const body = mode === 'register' ? { email, full_name: fullName, password } : { email, password };
        const result = await api(endpoint, null, { method: 'POST', body: JSON.stringify(body) });
        setChallengeId(result.challenge_id);
        setStep('otp');
        setNotice('Check your inbox for the 6-digit verification code. It expires in 5 minutes.');
      }
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function startRecovery(event) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      const requestEmail = isForgotEmail ? recoveryEmail : email;
      const endpoint = isForgotEmail ? '/api/auth/email/forgot' : '/api/auth/password/forgot';
      const body = isForgotEmail ? { recovery_email: requestEmail } : { email: requestEmail };
      const result = await api(endpoint, null, { method: 'POST', body: JSON.stringify(body) });
      setChallengeId(result.challenge_id);
      setOtp('');
      setStep('otp');
      setNotice(result.message);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function verify(event) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      if (isForgotPassword) {
        if (newPassword !== confirmPassword) {
          setError('New password and confirmation do not match.');
          return;
        }
        const result = await api('/api/auth/password/reset', null, {
          method: 'POST',
          body: JSON.stringify({ challenge_id: challengeId, code: otp, new_password: newPassword }),
        });
        setMode('login');
        setStep('credentials');
        setPassword('');
        setNewPassword('');
        setConfirmPassword('');
        setChallengeId('');
        setOtp('');
        setError('');
        setNotice(result.message);
        return;
      }
      if (isForgotEmail) {
        const result = await api('/api/auth/email/forgot/verify', null, {
          method: 'POST',
          body: JSON.stringify({ challenge_id: challengeId, code: otp }),
        });
        setProofToken(result.proof_token);
        setRecoveredEmails(result.masked_emails);
        setStep('reveal');
        setNotice('Your recovery address was verified. Sign-in emails are masked until you reveal them.');
        return;
      }
      const payload = await api('/api/auth/otp/verify', null, { method: 'POST', body: JSON.stringify({ challenge_id: challengeId, code: otp }) });
      onAuth(payload);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function revealEmails() {
    setBusy(true); setError('');
    try {
      const result = await api('/api/auth/email/forgot/reveal', null, {
        method: 'POST',
        body: JSON.stringify({ proof_token: proofToken }),
      });
      setRecoveredEmails(result.emails);
      setEmailRevealed(true);
      setProofToken('');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function resend() {
    setBusy(true); setError('');
    try {
      const result = await api('/api/auth/otp/resend', null, { method: 'POST', body: JSON.stringify({ challenge_id: challengeId }) });
      setNotice(result.message + ' The new code expires in 5 minutes.');
      setOtp('');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function changeMode(next) {
    setMode(next);
    setStep('credentials');
    setChallengeId('');
    setOtp('');
    setNewPassword('');
    setConfirmPassword('');
    setProofToken('');
    setRecoveredEmails([]);
    setEmailRevealed(false);
    setError('');
    setNotice('');
  }

  const title = isBootstrap
    ? 'Create your admin account.'
    : isOTP
      ? isForgotPassword ? 'Choose a new password.' : isForgotEmail ? 'Verify your recovery email.' : 'Enter your verification code.'
      : isForgotPassword ? 'Reset your password.'
        : isForgotEmail ? 'Find your sign-in email.'
          : isRegister ? 'Create your FinSight account.' : 'Your financial command center.';
  const subtitle = isBootstrap
    ? 'The first account becomes the workspace administrator and receives full workspace access.'
    : isOTP
      ? isForgotEmail ? 'Enter the one-time code sent to your verified recovery email.'
        : isForgotPassword ? 'Enter the code from your recovery inbox, then choose a new password.'
          : `We sent a one-time code to ${email}. Verify it to continue.`
      : isForgotEmail ? 'Use the recovery email address you previously verified in account security.'
        : isForgotPassword ? 'Enter the email address on your account. If it is eligible, we will send a recovery code.'
          : isRegister ? 'Create a workspace account. Email verification is required before access is granted.'
            : 'Sign in securely. Every password sign-in requires an email verification code.';

  return <div className="auth-page">
    <section className="auth-card">
      <div className="auth-brand"><div className="brand-mark">F</div><div><strong>FinSight <em>AI</em></strong><small>ENTERPRISE 3.1</small></div></div>
      <div className="auth-eyebrow">{isBootstrap ? 'FIRST-TIME WORKSPACE SETUP' : isRecovery ? 'ACCOUNT RECOVERY' : isOTP ? 'EMAIL VERIFICATION' : isRegister ? 'CREATE YOUR ACCOUNT' : 'WELCOME BACK'}</div>
      <h1>{step === 'reveal' ? 'Your sign-in email.' : title}</h1>
      <p className="auth-subtitle">{step === 'reveal' ? 'Your verified recovery address is linked to these account emails.' : subtitle}</p>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}
      {isRecovery && step === 'credentials' && <form onSubmit={startRecovery} className="auth-form">
        {isForgotEmail
          ? <label>Verified recovery email<input required type="email" value={recoveryEmail} onChange={(event) => setRecoveryEmail(event.target.value)} placeholder="recovery@company.com" autoComplete="email" /></label>
          : <label>Work email<input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" autoComplete="username" /></label>}
        <button className="btn btn-primary btn-wide" disabled={busy}>{busy ? 'Please wait…' : 'Send recovery code →'}</button>
      </form>}
      {isOTP && <form onSubmit={verify} className="auth-form">
        <label>6-digit email code<input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength="6" maxLength="6" value={otp} onChange={(event) => setOtp(event.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="000000" /></label>
        {isForgotPassword && <>
          <label>New password<input required type="password" minLength="12" maxLength="128" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
          <label>Confirm new password<input required type="password" minLength="12" maxLength="128" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} /></label>
          <small className="password-hint">At least 12 characters with upper/lower-case letters, a number and a symbol.</small>
        </>}
        <button className="btn btn-primary btn-wide" disabled={busy || otp.length !== 6}>{busy ? 'Verifying…' : isForgotPassword ? 'Reset password →' : isForgotEmail ? 'Verify recovery email →' : 'Verify and continue →'}</button>
        <button type="button" className="btn btn-secondary btn-wide" disabled={busy} onClick={resend}>Send a new code</button>
      </form>}
      {isForgotEmail && step === 'reveal' && <div className="auth-recovery-result">
        <div className="recovery-email-list">{recoveredEmails.map((item) => <strong key={item}>{item}</strong>)}</div>
        {!emailRevealed
          ? <button type="button" className="btn btn-primary btn-wide" disabled={busy} onClick={revealEmails}>{busy ? 'Loading…' : 'Reveal sign-in email'}</button>
          : <button type="button" className="btn btn-secondary btn-wide" onClick={() => changeMode('login')}>Return to sign in</button>}
      </div>}
      {!isRecovery && !isOTP && <form onSubmit={submit} className="auth-form">
        {(isBootstrap || isRegister) && <label>Full name<input required minLength="2" maxLength="120" value={fullName} onChange={(event) => setFullName(event.target.value)} placeholder="Your name" autoComplete="name" /></label>}
        {isBootstrap && <label>Workspace setup key <span className="muted-inline">(required in production; optional locally)</span><input type="password" value={bootstrapSecret} onChange={(event) => setBootstrapSecret(event.target.value)} placeholder="Enter your setup key" autoComplete="off" /></label>}
        <label>Work email<input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" autoComplete="username" /></label>
        <label>Password<input required type="password" minLength={isBootstrap || isRegister ? 12 : 1} maxLength="128" value={password} onChange={(event) => setPassword(event.target.value)} placeholder={isBootstrap || isRegister ? '12+ characters, upper/lower, number and symbol' : 'Enter your password'} autoComplete={isBootstrap || isRegister ? 'new-password' : 'current-password'} /></label>
        {(isBootstrap || isRegister) && <small className="password-hint">Use at least 12 characters with upper- and lower-case letters, a number and a symbol.</small>}
        <button className="btn btn-primary btn-wide" disabled={busy}>{busy ? 'Please wait…' : isBootstrap ? 'Create administrator →' : isRegister ? 'Create account and send code →' : 'Continue with email OTP →'}</button>
      </form>}
      {!isBootstrap && !isRecovery && !isOTP && <div className="auth-switch">{isRegister ? 'Already have an account?' : 'New to FinSight?'} <button type="button" onClick={() => changeMode(isRegister ? 'login' : 'register')}>{isRegister ? 'Sign in' : 'Create account'}</button></div>}
      {mode === 'login' && <div className="auth-recovery-links"><button type="button" onClick={() => changeMode('forgot-password')}>Forgot password?</button><button type="button" onClick={() => changeMode('forgot-email')}>Forgot sign-in email?</button></div>}
      {isRecovery && <div className="auth-switch"><button type="button" onClick={() => changeMode('login')}>← Back to sign in</button></div>}
      <div className="auth-foot"><span>Password-protected accounts</span><span>Email OTP verification</span></div>
    </section>
    <aside className="auth-visual">
      <img className="auth-visual-image" src={financeHero} alt="Financial growth illustration with stacked coins, a laptop dashboard, and a rising chart" />
      <div className="auth-visual-shade" />
      <div className="auth-visual-top"><span>FINSIGHT INTELLIGENCE</span><span><i /> PRIVATE WORKSPACE</span></div>
      <div className="auth-visual-copy"><span>SEE THE SIGNAL. PLAN WITH CONFIDENCE.</span><h2>Financial clarity,<br /><em>beautifully in view.</em></h2><p>Bring budgets, forecasts and financial signals into one thoughtful workspace.</p></div>
      <div className="auth-visual-proof"><div><strong>01</strong><span>Explainable analytics</span></div><div><strong>02</strong><span>Secure by design</span></div><div><strong>03</strong><span>Your data, your workspace</span></div></div>
      <div className="auth-side-note"><span className="pulse-dot" /> Deterministic finance calculations · Optional hosted AI</div>
    </aside>
  </div>;
}

function PageHeader({ eyebrow, title, subtitle, action }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{subtitle}</p></div>{action}</div>;
}

function OverviewPage({ token, user, setPage, setNotice, setError }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [file, setFile] = useState(null);
  const [importing, setImporting] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    try { setData(await api('/api/dashboard', token)); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }, [token, setError]);
  useEffect(() => { load(); }, [load]);

  async function importData(event) {
    event.preventDefault();
    if (!file) return;
    setImporting(true); setError('');
    try {
      const form = new FormData(); form.append('file', file);
      const result = await api('/api/financials/import', token, { method: 'POST', body: form });
      setNotice(`${result.records} financial records imported successfully.`); setFile(null); await load();
    } catch (err) { setError(err.message); }
    finally { setImporting(false); }
  }

  const summary = data?.summary;
  const largest = Math.max(1, ...(data?.variance || []).map((row) => Math.abs(row.variance)));
  return <>
    <PageHeader eyebrow="FINANCIAL PLANNING & ANALYSIS" title={`Good ${new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'}, ${user.full_name.split(' ')[0]}.`} subtitle="A clear view of financial performance, spend discipline and emerging signals." action={<button className="btn btn-quiet" onClick={load}>↻ Refresh</button>} />
    <div className="welcome-strip"><div><span className="welcome-kicker">WORKSPACE SNAPSHOT</span><strong>{summary?.records ?? '—'} <small>records analyzed</small></strong><p>{summary?.departments ?? '—'} departments · {summary?.currency || 'INR'} reporting currency</p></div><div className="welcome-mark">F<span>AI</span></div></div>
    <section className="kpi-grid">
      <KPI label="TOTAL BUDGET" value={loading ? '—' : currency(summary?.budget, summary?.currency)} hint="Approved budget" icon="↗" />
      <KPI label="ACTUAL EXPENDITURE" value={loading ? '—' : currency(summary?.actual, summary?.currency)} hint="Recorded spend" icon="◈" />
      <KPI label="NET VARIANCE" value={loading ? '—' : currency(summary?.variance, summary?.currency)} hint={summary?.status || 'Awaiting data'} tone={summary?.variance > 0 ? 'bad' : 'good'} icon={summary?.variance > 0 ? '!' : '✓'} />
      <KPI label="DEPARTMENTS" value={loading ? '—' : String(summary?.departments ?? 0)} hint="In this workspace" icon="⌘" />
    </section>
    <div className="overview-grid">
      <section className="surface variance-panel"><div className="section-heading"><div><span className="eyebrow">SPEND CONTROL</span><h2>Budget vs actual</h2></div><span className="tag">BY DEPARTMENT</span></div>
        {loading ? <div className="skeleton-list"><i/><i/><i/><i/></div> : data?.variance?.length ? <div className="variance-list">{data.variance.map((row) => <div className="variance-row" key={row.department}><div className="variance-meta"><strong>{row.department}</strong><span className={row.variance > 0 ? 'text-bad' : 'text-good'}>{row.variance > 0 ? '+' : ''}{currency(row.variance, summary?.currency)}</span></div><div className="bar-track"><div className="bar-fill budget-fill" style={{ width: `${Math.max(3, Math.abs(row.budget) / Math.max(1, summary?.budget || 1) * 100)}%` }}/><div className={`bar-fill actual-fill ${row.variance > 0 ? 'over' : 'under'}`} style={{ width: `${Math.max(3, Math.abs(row.actual) / Math.max(1, summary?.budget || 1) * 100)}%` }}/></div><div className="variance-caption"><span>Budget {currency(row.budget, summary?.currency)}</span><span>Actual {currency(row.actual, summary?.currency)}</span></div></div>)}</div> : <EmptyState title="No financial data yet" text="A workspace member can import a validated CSV or XLSX dataset."/>}
        <div className="legend"><span><i className="legend-budget"/> Budget</span><span><i className="legend-actual"/> Actual</span></div>
      </section>
      <section className="surface exceptions-panel"><div className="section-heading"><div><span className="eyebrow">EXCEPTIONS</span><h2>Needs attention</h2></div><span className="count-tag">{data?.anomalies?.length || 0} FLAGS</span></div>
        {data?.anomalies?.length ? <div className="exception-list">{data.anomalies.slice(0, 7).map((item, index) => <div className="exception-row" key={`${item.department}-${item.category}-${index}`}><span className={`severity-dot ${item.severity || 'medium'}`}/><div><strong>{item.department} · {item.category}</strong><small>{item.variance_pct == null ? 'Unbudgeted spend' : `${Number(item.variance_pct).toFixed(1)}% above budget`}</small></div><b>{currency(item.variance, summary?.currency)}</b></div>)}</div> : <EmptyState title="No material flags" text="Rules flag spend more than 10% over budget or spend against a zero budget."/>}
      </section>
    </div>
    <section className="surface insight-panel"><div className="insight-icon">✧</div><div><span className="eyebrow">FINANCIAL INTELLIGENCE</span><h2>Move from reporting to foresight</h2><p>Explore explainable forecasts, what-if scenarios, document research, the AI copilot and downloadable workbooks—all features are available to every signed-in workspace member.</p></div><button className="btn btn-secondary" onClick={() => setPage('Forecasting')}>Explore forecasting →</button></section>
    <section className="surface import-panel"><div className="section-heading"><div><span className="eyebrow">WORKSPACE DATA</span><h2>Import financial data</h2><p>Replace the shared workspace dataset with a validated CSV or XLSX workbook.</p></div><span className="tag">AVAILABLE TO MEMBERS</span></div><form className="import-form" onSubmit={importData}><label className="file-picker">{file ? file.name : 'Choose a .csv or .xlsx file'}<input type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)}/></label><button className="btn btn-primary" disabled={!file || importing}>{importing ? 'Importing…' : 'Import dataset →'}</button></form><small className="muted">Importing replaces the financial dataset for everyone in this workspace. Required columns: department, category, period, budget, actual. Maximum upload size: 15 MB.</small></section>
  </>;
}

function KPI({ label, value, hint, icon, tone = '' }) {
  return <article className="kpi-card"><div className="kpi-top"><span>{label}</span><i className={tone}>{icon}</i></div><strong>{value}</strong><small>{hint}</small></article>;
}

function EmptyState({ title, text }) {
  return <div className="empty-state"><span>◇</span><strong>{title}</strong><p>{text}</p></div>;
}

function ForecastPage({ token }) {
  const [data, setData] = useState(null); const [metric, setMetric] = useState('actual'); const [periods, setPeriods] = useState('4'); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  async function run() { setBusy(true); setError(''); try { setData(await api(`/api/forecast?metric=${metric}&periods=${periods}`, token)); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  useEffect(() => { run(); }, []);
  return <><PageHeader eyebrow="PREDICTIVE ANALYTICS" title="Forecasting" subtitle="A transparent baseline forecast with indicative residual-based ranges. Use it as a planning signal, not a guarantee."/>
    <section className="surface control-panel"><label>Metric<select value={metric} onChange={(e) => setMetric(e.target.value)}><option value="actual">Actual spend</option><option value="budget">Budget</option><option value="revenue">Revenue</option></select></label><label>Forecast horizons<select value={periods} onChange={(e) => setPeriods(e.target.value)}>{[2,3,4,6,8,12,24].map((v) => <option key={v} value={v}>{v} periods</option>)}</select></label><button className="btn btn-primary" onClick={run} disabled={busy}>{busy ? 'Calculating…' : 'Run forecast →'}</button></section>
    {error && <div className="alert alert-error">{error}</div>}
    {data && <><section className="surface"><div className="section-heading"><div><span className="eyebrow">MODEL OUTPUT</span><h2>{metric[0].toUpperCase()+metric.slice(1)} projection</h2></div><span className="tag">OLS TREND</span></div><div className="forecast-visual">{[...(data.history || []), ...(data.forecast || [])].map((item, index) => { const max = Math.max(1, ...[...(data.history || []), ...(data.forecast || [])].map((x) => x.value)); return <div className={`forecast-column ${item.kind}`} key={`${item.period}-${index}`}><div className="forecast-value">{currency(item.value)}</div><div className="forecast-bar-wrap"><i style={{ height: `${Math.max(4, item.value / max * 100)}%` }}/></div><small>{item.period}</small></div>; })}</div><div className="forecast-warning">ⓘ {data.warning} Model: {data.method}.</div></section><section className="surface"><div className="section-heading"><div><span className="eyebrow">FORECAST TABLE</span><h2>Indicative ranges</h2></div></div><div className="table-scroll"><table><thead><tr><th>Period</th><th>Forecast</th><th>Lower range</th><th>Upper range</th></tr></thead><tbody>{data.forecast.map((item) => <tr key={item.period}><td>{item.period}</td><td><strong>{currency(item.value)}</strong></td><td>{currency(item.lower_bound)}</td><td>{currency(item.upper_bound)}</td></tr>)}</tbody></table></div></section></>}
  </>;
}


function MLStudioPage({ token }) {
  const [metric, setMetric] = useState('actual');
  const [periods, setPeriods] = useState('4');
  const [run, setRun] = useState(null);
  const [runs, setRuns] = useState([]);
  const [anomalyReport, setAnomalyReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const [history, anomalies] = await Promise.all([
        api('/api/ml/runs?limit=20', token),
        api('/api/ml/anomalies', token),
      ]);
      setRuns(history);
      setAnomalyReport(anomalies);
    } catch (err) { setError(err.message); }
  }, [token]);

  useEffect(() => { load(); }, [load]);

  async function train(event) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const result = await api(`/api/ml/forecast/run?metric=${metric}&periods=${periods}`, token, { method: 'POST' });
      setRun(result);
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  const evaluation = run?.evaluation;
  return <>
    <PageHeader eyebrow="AI / ML ENGINEERING WORKBENCH" title="ML Studio" subtitle="Train a compact time-series model, validate it on a chronological holdout, compare it with a naïve baseline and inspect robust outlier signals." action={<button className="btn btn-quiet" onClick={load}>↻ Refresh</button>} />
    <section className="surface control-panel">
      <form className="control-panel" onSubmit={train}>
        <label>Target metric<select value={metric} onChange={(event) => setMetric(event.target.value)}><option value="actual">Actual spend</option><option value="budget">Budget</option><option value="revenue">Revenue</option></select></label>
        <label>Forecast horizon<select value={periods} onChange={(event) => setPeriods(event.target.value)}>{[1,2,3,4,6,8,12,24].map((value) => <option key={value} value={value}>{value} periods</option>)}</select></label>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Training & evaluating…' : 'Train and evaluate model →'}</button>
      </form>
    </section>
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {run && <>
      <section className="surface">
        <div className="section-heading"><div><span className="eyebrow">SELECTED MODEL</span><h2>{run.algorithm.replaceAll('_', ' ')}</h2><p>Run #{run.run_id} · {run.training_points} train points · {run.validation_points} holdout points</p></div><span className="tag">{run.metric.toUpperCase()}</span></div>
        <div className="kpi-grid ml-metrics">
          <KPI label="HOLDOUT MAE" value={evaluation.mae.toLocaleString('en-IN')} hint="Mean absolute error" />
          <KPI label="HOLDOUT RMSE" value={evaluation.rmse.toLocaleString('en-IN')} hint="Root mean squared error" />
          <KPI label="HOLDOUT MAPE" value={evaluation.mape_pct == null ? 'N/A' : `${evaluation.mape_pct}%`} hint="Zero actuals excluded" />
          <KPI label="NAÏVE BASELINE MAE" value={evaluation.baseline_mae.toLocaleString('en-IN')} hint="Last value carried forward" />
        </div>
        <div className="forecast-warning">ⓘ {run.warning} Validation: {evaluation.validation_strategy.replaceAll('_', ' ')}. Validation periods: {(evaluation.validation_periods || []).join(', ')}.</div>
      </section>
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">OUT-OF-SAMPLE FORECAST</span><h2>Future projections</h2></div><span className="tag">INDICATIVE RANGE</span></div><div className="table-scroll"><table><thead><tr><th>Period</th><th>Forecast</th><th>Lower bound</th><th>Upper bound</th></tr></thead><tbody>{run.forecast.map((item) => <tr key={item.period}><td>{item.period}</td><td><strong>{currency(item.value)}</strong></td><td>{currency(item.lower_bound)}</td><td>{currency(item.upper_bound)}</td></tr>)}</tbody></table></div></section>
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">MODEL CARD</span><h2>Feature & validation notes</h2></div></div><ul className="ml-notes"><li>Features: {run.features.features.join(', ')}.</li><li>Aggregation: {run.features.aggregation}.</li><li>Candidate models: {run.features.candidate_models.join(', ')}.</li><li>Selection rule: {run.features.selection_rule}.</li><li>{run.features.model_artifact}.</li></ul></section>
    </>}
    <section className="surface"><div className="section-heading"><div><span className="eyebrow">UNSUPERVISED EXCEPTION SCAN</span><h2>Robust variance outliers</h2></div><span className="tag">{anomalyReport?.detector?.toUpperCase() || 'ROBUST MAD'}</span></div>
      {anomalyReport?.anomalies?.length ? <div className="table-scroll"><table><thead><tr><th>Department</th><th>Category</th><th>Variance %</th><th>Robust score</th><th>Severity</th></tr></thead><tbody>{anomalyReport.anomalies.map((item, index) => <tr key={`${item.department}-${item.category}-${index}`}><td>{item.department}</td><td>{item.category}</td><td>{Number(item.variance_pct).toFixed(1)}%</td><td>{item.robust_score}</td><td>{item.severity}</td></tr>)}</tbody></table></div> : <EmptyState title="No robust outliers reported" text={anomalyReport?.note || 'More department/category observations may be needed for robust scoring.'}/>}
      {anomalyReport?.note && <p className="forecast-warning">{anomalyReport.note}</p>}
    </section>
    <section className="surface"><div className="section-heading"><div><span className="eyebrow">MODEL REGISTRY</span><h2>Recent training runs</h2></div><span className="tag">LATEST 20</span></div>{runs.length ? <div className="table-scroll"><table><thead><tr><th>Run</th><th>Metric</th><th>Algorithm</th><th>MAE</th><th>Created</th></tr></thead><tbody>{runs.map((item) => <tr key={item.id}><td>#{item.id}</td><td>{item.metric}</td><td>{item.algorithm.replaceAll('_', ' ')}</td><td>{Number(item.evaluation.mae).toLocaleString('en-IN')}</td><td>{new Date(item.created_at).toLocaleString()}</td></tr>)}</tbody></table></div> : <EmptyState title="No training runs yet" text="Run the training workflow to create an auditable model evaluation record."/>}</section>
  </>;
}

function AdvancedAIPage({ token }) {
  const [status, setStatus] = useState(null);
  const [runs, setRuns] = useState([]);
  const [metric, setMetric] = useState('actual');
  const [periods, setPeriods] = useState('4');
  const [backend, setBackend] = useState('auto');
  const [latestRun, setLatestRun] = useState(null);
  const [activeForecast, setActiveForecast] = useState(null);
  const [drift, setDrift] = useState(null);
  const [sentimentText, setSentimentText] = useState('Revenue growth accelerated while operating expenses remained stable.');
  const [sentiment, setSentiment] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    try {
      const [capabilities, history] = await Promise.all([
        api('/api/ml/advanced/status', token),
        api('/api/ml/advanced/runs?limit=12', token),
      ]);
      setStatus(capabilities);
      setRuns(history);
    } catch (err) { setError(err.message); }
  }, [token]);
  useEffect(() => { load(); }, [load]);

  async function train(event) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      const result = await api(`/api/ml/advanced/train?metric=${metric}&periods=${periods}&backend=${backend}`, token, { method: 'POST' });
      setLatestRun(result);
      setNotice(result.promoted ? 'The candidate passed the promotion gate and is now the active model.' : 'Training finished. The model was recorded but did not pass the automatic promotion gate.');
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function loadActiveForecast() {
    setBusy(true); setError('');
    try {
      setActiveForecast(await api(`/api/ml/advanced/forecast?metric=${metric}&periods=${periods}`, token));
    } catch (err) { setError(err.message); setActiveForecast(null); }
    finally { setBusy(false); }
  }

  async function scanDrift() {
    setBusy(true); setError('');
    try { setDrift(await api('/api/ml/advanced/drift', token, { method: 'POST' })); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function runSentiment(event) {
    event.preventDefault(); setBusy(true); setError(''); setSentiment(null);
    try { setSentiment(await api('/api/ml/advanced/sentiment', token, { method: 'POST', body: JSON.stringify({ text: sentimentText }) })); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function manualRetrain() {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api('/api/ml/advanced/retraining/run', token, { method: 'POST' });
      setLatestRun(result);
      setNotice(result.promoted ? 'Retraining completed and the model was promoted.' : 'Retraining completed; the candidate was not promoted.');
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  const packageRows = [
    ['PyTorch', 'pytorch', 'Sequence transformer training'],
    ['TensorFlow', 'tensorflow', 'Alternative neural backend'],
    ['Hugging Face Transformers', 'transformers', 'FinBERT sentiment model'],
    ['Sentence Transformers', 'sentence_transformers', 'Semantic document embeddings'],
    ['ChromaDB', 'chromadb', 'Persistent vector database'],
    ['FAISS', 'faiss', 'Local similarity index'],
    ['LangChain', 'langchain', 'Document and retrieval pipeline'],
    ['LangGraph', 'langgraph', 'Multi-agent workflow graph'],
    ['MLflow', 'mlflow', 'Experiment tracking and registry'],
    ['Evidently', 'evidently', 'Data drift reports'],
    ['APScheduler', 'apscheduler', 'Scheduled retraining jobs'],
  ];

  return <>
    <PageHeader eyebrow="MODEL OPERATIONS & RETRIEVAL" title="AI Operations" subtitle="Control financial sequence models, hybrid retrieval, agent orchestration, experiment tracking and drift-aware retraining." action={<button className="btn btn-quiet" onClick={load}>↻ Refresh status</button>} />
    <section className="aiops-hero">
      <div><span className="eyebrow">FINSIGHT INTELLIGENCE STACK</span><h2>From financial signals to governed models.</h2><p>Neural forecasts, grounded document retrieval and auditable model promotion in one workspace.</p></div>
      <div className="aiops-orbit" aria-hidden="true"><span>AI</span><i/><b/><em/></div>
    </section>
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    {notice && <div className="alert alert-success" role="status">{notice}</div>}
    <section className="kpi-grid aiops-kpis">
      <KPI label="TRAINING DEVICE" value={status?.device?.device?.toUpperCase() || 'CHECKING'} hint={status?.device?.gpu_name || 'CUDA auto-detection with CPU fallback'} icon="◈" />
      <KPI label="VECTOR BACKENDS" value={String(status?.features?.vector_backends?.length ?? 0)} hint={(status?.features?.vector_backends || []).join(' · ') || 'Lexical retrieval fallback'} icon="◎" />
      <KPI label="RECORDED RUNS" value={String(runs.length)} hint="Advanced model history" icon="↗" />
      <KPI label="SCHEDULER" value={status?.retraining?.running ? 'RUNNING' : status?.retraining?.enabled ? 'CONFIGURED' : 'OFF'} hint={status?.retraining?.interval_hours ? `Every ${status.retraining.interval_hours} hours` : 'Enable with AUTO_RETRAIN_ENABLED=true'} icon="◷" />
    </section>
    <section className="surface aiops-surface">
      <div className="section-heading"><div><span className="eyebrow">RUNTIME CAPABILITIES</span><h2>Installed AI/ML components</h2><p>Availability is detected from the active Python environment.</p></div><span className="tag">LIVE CHECK</span></div>
      <div className="aiops-package-grid">{packageRows.map(([label, key, description]) => {
        const available = !!status?.packages?.[key];
        return <article className="aiops-package" key={key}><span className={`aiops-check ${available ? 'available' : ''}`}>{available ? '✓' : '○'}</span><div><strong>{label}</strong><small>{description}</small></div><span className={`aiops-state ${available ? 'ready' : ''}`}>{available ? 'AVAILABLE' : 'NOT INSTALLED'}</span></article>;
      })}</div>
      {!status && <p className="muted">Loading runtime capabilities…</p>}
    </section>
    <section className="two-column-panels aiops-training-grid">
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">DEEP LEARNING</span><h2>Train financial transformer</h2><p>Requires 8+ periods for neural training; shorter histories safely use the statistical baseline.</p></div><span className="tag">TRAIN / EVALUATE</span></div>
        <form className="scenario-form aiops-form" onSubmit={train}>
          <label>Target metric<select value={metric} onChange={(event) => setMetric(event.target.value)}><option value="actual">Actual spend</option><option value="budget">Budget</option><option value="revenue">Revenue</option></select></label>
          <label>Forecast horizon<select value={periods} onChange={(event) => setPeriods(event.target.value)}>{[1,2,3,4,6,8,12,24].map((value) => <option key={value} value={value}>{value} periods</option>)}</select></label>
          <label>Training backend<select value={backend} onChange={(event) => setBackend(event.target.value)}><option value="auto">Auto (GPU/CPU fallback)</option><option value="pytorch">PyTorch</option><option value="tensorflow">TensorFlow</option><option value="baseline">NumPy baseline</option></select></label>
          <button className="btn btn-primary" disabled={busy}>{busy ? 'Training…' : 'Train and validate →'}</button>
        </form>
        {latestRun && <div className="aiops-result"><div className="section-heading"><div><span className="eyebrow">LATEST RESULT</span><h2>{latestRun.algorithm.replaceAll('_', ' ')}</h2></div><span className={`tag ${latestRun.promoted ? 'tag-admin' : ''}`}>{latestRun.promoted ? 'PROMOTED' : 'NOT PROMOTED'}</span></div><div className="aiops-result-metrics"><div><small>HOLDOUT MAE</small><strong>{Number(latestRun.evaluation.mae).toLocaleString('en-IN')}</strong></div><div><small>BASELINE MAE</small><strong>{Number(latestRun.evaluation.baseline_mae ?? 0).toLocaleString('en-IN')}</strong></div><div><small>DEVICE</small><strong>{latestRun.device.toUpperCase()}</strong></div></div><p>{latestRun.warning}</p></div>}
        <div className="button-row"><button type="button" className="btn btn-secondary" onClick={loadActiveForecast} disabled={busy}>Run promoted model →</button><small className="muted">Available after a neural candidate passes the promotion gate.</small></div>
        {activeForecast && <div className="aiops-result"><div className="section-heading"><div><span className="eyebrow">ACTIVE MODEL INFERENCE</span><h2>{activeForecast.algorithm?.replaceAll('_', ' ') || 'Promoted forecast'}</h2></div><span className="tag">{activeForecast.device.toUpperCase()}</span></div><div className="table-scroll"><table><thead><tr><th>Period</th><th>Forecast</th><th>Lower bound</th><th>Upper bound</th></tr></thead><tbody>{activeForecast.forecast.map((item) => <tr key={item.period}><td>{item.period}</td><td><strong>{Number(item.value).toLocaleString('en-IN')}</strong></td><td>{Number(item.lower_bound).toLocaleString('en-IN')}</td><td>{Number(item.upper_bound).toLocaleString('en-IN')}</td></tr>)}</tbody></table></div><p>{activeForecast.warning}</p></div>}
      </section>
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">MODEL HEALTH</span><h2>Drift monitoring</h2><p>Compare earlier and recent workspace data distributions.</p></div><span className="tag">PSI / EVIDENTLY</span></div>
        <button className="btn btn-secondary" onClick={scanDrift} disabled={busy}>Run drift scan →</button>
        {drift && <div className="aiops-drift"><span className={`aiops-drift-status ${drift.status === 'drift_detected' ? 'drift' : ''}`}>{drift.status.replaceAll('_', ' ').toUpperCase()}</span><p>{drift.note}</p>{drift.features?.map((item) => <div className="aiops-drift-row" key={item.feature}><span>{item.feature}</span><strong>PSI {item.psi}</strong><b>{item.drift_detected ? 'DRIFT' : 'STABLE'}</b></div>)}<small>{drift.evidently?.report_generated ? 'Evidently report generated.' : 'PSI fallback is active; Evidently report is not available in this environment.'}</small></div>}
      </section>
    </section>
    <section className="two-column-panels">
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">HUGGING FACE / FINBERT</span><h2>Financial sentiment analysis</h2><p>Classify supplied financial text as positive, neutral or negative.</p></div><span className="tag">OPTIONAL MODEL DOWNLOAD</span></div><form className="aiops-sentiment-form" onSubmit={runSentiment}><textarea rows="4" maxLength="12000" value={sentimentText} onChange={(event) => setSentimentText(event.target.value)} /><button className="btn btn-primary" disabled={busy || sentimentText.trim().length === 0}>Analyze sentiment →</button></form>{sentiment && <div className="aiops-result"><strong className="aiops-sentiment-label">{sentiment.label.toUpperCase()} · {(sentiment.confidence * 100).toFixed(1)}% confidence</strong><div className="aiops-score-list">{Object.entries(sentiment.scores).map(([label, score]) => <span key={label}>{label}: {(score * 100).toFixed(1)}%</span>)}</div><p>{sentiment.warning}</p></div>}</section>
      <section className="surface"><div className="section-heading"><div><span className="eyebrow">AUTOMATION</span><h2>Retraining controls</h2><p>Scheduled model refresh is environment-controlled and disabled by default.</p></div><span className="tag">WORKSPACE MODELING</span></div><div className="aiops-retraining"><div><small>STATUS</small><strong>{status?.retraining?.running ? 'Scheduler running' : status?.retraining?.enabled ? 'Enabled, scheduler unavailable' : 'Disabled'}</strong></div><p>{status?.retraining?.promotion_policy || 'Only models that outperform the holdout baseline can be promoted.'}</p><button className="btn btn-secondary" disabled={busy} onClick={manualRetrain}>Run retraining now →</button><small>Manual retraining can affect the model used by the shared workspace. To enable scheduled execution, set AUTO_RETRAIN_ENABLED=true and RETRAIN_INTERVAL_HOURS=24 in the backend .env, then restart the API.</small></div></section>
    </section>
    <section className="surface"><div className="section-heading"><div><span className="eyebrow">EXPERIMENT HISTORY</span><h2>Recent advanced runs</h2></div><span className="tag">LATEST 12</span></div>{runs.length ? <div className="table-scroll"><table><thead><tr><th>Run</th><th>Model</th><th>Metric</th><th>Backend</th><th>Device</th><th>MAE</th><th>Registry</th></tr></thead><tbody>{runs.map((item) => <tr key={item.id}><td>#{item.id}</td><td>{item.algorithm.replaceAll('_', ' ')}</td><td>{item.metric}</td><td>{item.backend}</td><td>{item.device}</td><td>{Number(item.evaluation.mae).toLocaleString('en-IN')}</td><td>{item.promoted ? 'ACTIVE' : 'CANDIDATE'}</td></tr>)}</tbody></table></div> : <EmptyState title="No advanced model runs yet" text="Run the transformer training workflow to populate this history."/>}</section>
  </>;
}

function ScenarioPage({ token }) {
  const [cost, setCost] = useState('5'); const [revenue, setRevenue] = useState('100000'); const [revChange, setRevChange] = useState('3'); const [result, setResult] = useState(null); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  async function submit(event) { event.preventDefault(); setBusy(true); setError(''); try { setResult(await api('/api/scenario', token, { method: 'POST', body: JSON.stringify({ cost_change_pct: Number(cost), revenue: Number(revenue), revenue_change_pct: Number(revChange) }) })); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  return <><PageHeader eyebrow="WHAT-IF MODELING" title="Scenario studio" subtitle="Change assumptions and see their direct impact using deterministic calculations. No AI is used for arithmetic."/>
    <section className="surface scenario-surface"><form className="scenario-form" onSubmit={submit}><label>Expense change (%)<input type="number" min="-100" max="500" step="0.5" value={cost} onChange={(e) => setCost(e.target.value)}/><small>Applied to current actual expenditure.</small></label><label>Baseline revenue<input type="number" min="0" max="1000000000000" step="1000" value={revenue} onChange={(e) => setRevenue(e.target.value)}/><small>Enter a baseline revenue assumption.</small></label><label>Revenue change (%)<input type="number" min="-100" max="500" step="0.5" value={revChange} onChange={(e) => setRevChange(e.target.value)}/><small>Applied to the revenue assumption.</small></label><button className="btn btn-primary" disabled={busy}>{busy ? 'Modeling…' : 'Calculate scenario →'}</button></form>{error && <div className="alert alert-error">{error}</div>}</section>
    {result && <section className="kpi-grid scenario-results"><KPI label="BASE EXPENSE" value={currency(result.base_cost)} hint="Current actual expenditure"/><KPI label="ADJUSTED EXPENSE" value={currency(result.adjusted_cost)} hint={`${cost}% cost assumption`}/><KPI label="EXPENSE DELTA" value={currency(result.cost_delta)} hint="Change vs baseline" tone={result.cost_delta > 0 ? 'bad' : 'good'}/><KPI label="ADJUSTED REVENUE" value={currency(result.adjusted_revenue)} hint={`${revChange}% revenue assumption`}/></section>}
    {result && <section className="surface net-result"><span className="eyebrow">SCENARIO NET POSITION</span><strong>{currency(result.net_after_scenario)}</strong><p>Adjusted revenue minus adjusted expenditure. Revenue is the assumption you supplied, not a measured value in your dataset.</p></section>}
  </>;
}

function DocumentsPage({ token }) {
  const [file, setFile] = useState(null); const [docs, setDocs] = useState([]); const [query, setQuery] = useState(''); const [results, setResults] = useState([]); const [answer, setAnswer] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const load = useCallback(async () => { try { setDocs(await api('/api/documents', token)); } catch (err) { setError(err.message); } }, [token]);
  useEffect(() => { load(); }, [load]);
  async function upload(event) { event.preventDefault(); if (!file) return; setBusy(true); setError(''); try { const form = new FormData(); form.append('file', file); const result = await api('/api/documents/upload', token, { method: 'POST', body: form }); setAnswer(`Indexed ${result.filename} into ${result.chunks} searchable chunks.`); setFile(null); await load(); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  async function search(event) { event.preventDefault(); if (query.trim().length < 3) return; setBusy(true); setError(''); try { const result = await api(`/api/documents/search?q=${encodeURIComponent(query)}`, token); setResults(result.results); setAnswer(result.results.length ? `Found ${result.results.length} relevant excerpts.` : 'No matching excerpts found in the uploaded workspace documents.'); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  async function ask(event) { event.preventDefault(); if (query.trim().length < 3) return; setBusy(true); setError(''); try { const result = await api('/api/chat', token, { method: 'POST', body: JSON.stringify({ question: query }) }); setAnswer(result.answer); setResults([]); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  return <><PageHeader eyebrow="DOCUMENT INTELLIGENCE" title="Documents & AI" subtitle="Search workspace policy and finance documents using hybrid lexical and optional semantic retrieval. Hosted LLM synthesis remains optional."/>
    <section className="two-column-panels"><section className="surface"><div className="section-heading"><div><span className="eyebrow">KNOWLEDGE BASE</span><h2>Upload a document</h2></div><span className="tag">PDF · TXT · MD</span></div><form className="document-upload" onSubmit={upload}><label className="file-picker">{file ? file.name : 'Choose a document'}<input type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] || null)}/></label><button className="btn btn-primary" disabled={!file || busy}>{busy ? 'Processing…' : 'Index document'}</button></form><div className="doc-list">{docs.map((doc) => <div className="doc-row" key={doc.id}><span className="doc-icon">▤</span><div><strong>{doc.filename}</strong><small>{new Date(doc.created_at).toLocaleString()}</small></div><span className="indexed-pill">INDEXED</span></div>)}{!docs.length && <EmptyState title="No documents uploaded" text="Upload finance policies, guidelines or reports to search them in this workspace."/>}</div></section>
    <section className="surface"><div className="section-heading"><div><span className="eyebrow">FINANCE COPILOT</span><h2>Ask your workspace</h2></div><span className="tag">AI-ASSISTED</span></div><form className="search-form" onSubmit={search}><textarea value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search a policy or ask a financial question…" rows="4"/><div className="button-row"><button type="submit" className="btn btn-secondary" disabled={busy || query.trim().length < 3}>Search documents</button><button type="button" className="btn btn-primary" disabled={busy || query.trim().length < 3} onClick={ask}>Ask FinSight →</button></div></form>{answer && <div className="ai-answer"><span className="eyebrow">RESPONSE</span><p>{answer}</p></div>}{results.map((item, index) => <article className="search-result" key={`${item.source}-${item.chunk}-${index}`}><div><strong>{item.source}</strong><span>Chunk {item.chunk + 1} · relevance {item.score}</span></div><p>{item.content}</p></article>)}{error && <div className="alert alert-error">{error}</div>}</section></section>
  </>;
}

function ReportsPage({ token }) {
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  async function download() { setBusy(true); setError(''); try { const response = await fetch('/api/reports/excel', { headers: { Authorization: `Bearer ${token}` } }); if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.detail || 'Report generation failed.'); } const blob = await response.blob(); const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'finsight-financial-report.xlsx'; anchor.click(); URL.revokeObjectURL(url); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  return <><PageHeader eyebrow="EXPORT CENTER" title="Financial reports" subtitle="Generate a workbook with an executive summary, department variance analysis and the normalized source dataset."/><section className="surface report-export"><div className="report-file-icon">XLS</div><div className="report-copy"><span className="eyebrow">EXCEL WORKBOOK</span><h2>FinSight financial performance report</h2><p>Three worksheets · Current workspace dataset · .xlsx</p></div><button className="btn btn-primary" onClick={download} disabled={busy}>{busy ? 'Preparing…' : 'Download workbook ↓'}</button></section>{error && <div className="alert alert-error">{error}</div>}</>;
}

function AdminPage({ token, user, setNotice, setError }) {
  const [users, setUsers] = useState([]); const [overview, setOverview] = useState(null); const [audit, setAudit] = useState([]);
  const [form, setForm] = useState({ full_name: '', email: '', password: '', role: 'user' }); const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { const [u, o, a] = await Promise.all([api('/api/admin/users', token), api('/api/admin/overview', token), api('/api/admin/audit?limit=30', token)]); setUsers(u); setOverview(o); setAudit(a); } catch (err) { setError(err.message); } }, [token, setError]);
  useEffect(() => { load(); }, [load]);
  async function create(event) { event.preventDefault(); setBusy(true); setError(''); try { const created = await api('/api/admin/users', token, { method: 'POST', body: JSON.stringify(form) }); setNotice(`Created ${created.email}.`); setForm({ full_name: '', email: '', password: '', role: 'user' }); await load(); } catch (err) { setError(err.message); } finally { setBusy(false); } }
  async function update(target, patch) { setError(''); try { await api(`/api/admin/users/${target.id}`, token, { method: 'PATCH', body: JSON.stringify(patch) }); setNotice(`Updated access for ${target.email}.`); await load(); } catch (err) { setError(err.message); } }
  return <><PageHeader eyebrow="WORKSPACE GOVERNANCE" title="User & access control" subtitle="Create accounts, manage administrator roles and review workspace activity. All members have full product-feature access."/>
    <section className="kpi-grid admin-kpis"><KPI label="TOTAL USERS" value={overview?.users ?? '—'} hint="Workspace accounts"/><KPI label="ACTIVE USERS" value={overview?.active_users ?? '—'} hint="Can sign in"/><KPI label="FINANCIAL RECORDS" value={overview?.financial_records ?? '—'} hint="Shared workspace data"/><KPI label="DOCUMENTS" value={overview?.documents ?? '—'} hint="Workspace knowledge base"/></section>
    <section className="two-column-panels admin-layout"><section className="surface"><div className="section-heading"><div><span className="eyebrow">ACCOUNT PROVISIONING</span><h2>Create workspace user</h2></div><span className="tag tag-admin">ADMIN ONLY</span></div><form className="admin-create-form" onSubmit={create}><label>Full name<input required minLength="2" maxLength="120" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })}/></label><label>Email address<input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })}/></label><label>Temporary password<input type="password" required minLength="12" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })}/><small>12+ chars, upper/lower, number and symbol. Share securely.</small></label><label>Role<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="user">Workspace user</option><option value="admin">Administrator</option></select></label><button className="btn btn-primary btn-wide" disabled={busy}>{busy ? 'Creating…' : 'Create user →'}</button></form></section>
    <section className="surface access-guide"><div className="section-heading"><div><span className="eyebrow">ACCESS MODEL</span><h2>Workspace permissions</h2></div></div><div className="permission-card"><span className="permission-symbol admin-symbol">A</span><div><strong>Administrator</strong><small>All product features plus account provisioning, role management and audit visibility.</small></div><span className="access-badge">ADMIN</span></div><div className="permission-card"><span className="permission-symbol standard-symbol">U</span><div><strong>Workspace user</strong><small>Full access to finance, forecasting, ML, scenarios, documents, AI and reports.</small></div><span className="access-badge standard-badge">FULL ACCESS</span></div></section></section>
    <section className="surface user-table-surface"><div className="section-heading"><div><span className="eyebrow">DIRECTORY</span><h2>Workspace users</h2></div><button className="btn btn-quiet" onClick={load}>↻ Refresh</button></div><div className="table-scroll"><table><thead><tr><th>User</th><th>Role</th><th>Status</th><th>Created</th></tr></thead><tbody>{users.map((item) => <tr key={item.id}><td><div className="table-user"><span className="mini-avatar">{initials(item.full_name)}</span><div><strong>{item.full_name}</strong><small>{item.email}</small></div></div></td><td><select aria-label={`Role for ${item.email}`} value={item.role} disabled={item.id === user.id} onChange={(e) => update(item, { role: e.target.value })}><option value="admin">Admin</option><option value="user">User</option></select></td><td><button className={`status-toggle ${item.is_active ? 'enabled' : ''}`} disabled={item.id === user.id} onClick={() => update(item, { is_active: !item.is_active })}>{item.is_active ? 'Active' : 'Inactive'}</button></td><td>{item.created_at ? new Date(item.created_at).toLocaleDateString() : '—'}</td></tr>)}</tbody></table></div></section>
    <section className="surface audit-surface"><div className="section-heading"><div><span className="eyebrow">AUDIT TRAIL</span><h2>Recent workspace activity</h2></div><span className="tag">LATEST 30</span></div>{audit.length ? <div className="audit-list">{audit.map((item) => <div className="audit-row" key={item.id}><i/><div><strong>{item.action}</strong><small>{item.detail || item.target_type}</small></div><time>{new Date(item.created_at).toLocaleString()}</time></div>)}</div> : <EmptyState title="No activity recorded yet" text="Administrative and import actions will appear here."/>}</section>
  </>;
}
