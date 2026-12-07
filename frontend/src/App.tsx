// [修正1] useCallback を追加
import { useCallback, useEffect, useRef, useState } from "react";
import { prepApi } from "./api/prepApi";
import { ChecklistSection } from "./components/ChecklistSection";
import { OrganizedNotesCard } from "./components/OrganizedNotesCard";
import { PrepInputForm } from "./components/PrepInputForm";
import { SAMPLE_RAW_NOTES } from "./data/mockPrepSheet";
import type { ChecklistItem, PrepSheet } from "./types/prep";

import { createCheckoutSession, fetchBillingStatus } from "./api/billingApi";
import type { BillingStatusResponse } from "./types/billing";
import { BillingPanel } from "./components/BillingPanel";

import { GoogleLogin, type CredentialResponse } from "@react-oauth/google";
import {
  clearAuthSession,
  fetchCurrentUser,
  getAccessToken,
  getStoredUser,
  loginWithGoogleCredential,
} from "./api/authClient";
import type { AuthUser } from "./types/auth";

export function App() {
  const [currentSheetId, setCurrentSheetId] = useState<number | null>(null);
  const [title, setTitle] = useState<string>("Dinner Service Prep");
  const [rawInput, setRawInput] = useState<string>(SAMPLE_RAW_NOTES);
  const [organizedNotes, setOrganizedNotes] = useState<string>("");
  const [items, setItems] = useState<ChecklistItem[]>([]);

  const [isLoadingInitial, setIsLoadingInitial] = useState<boolean>(true);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [isSavingNotes, setIsSavingNotes] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [billing, setBilling] = useState<BillingStatusResponse | null>(null);
  const [isCheckoutLoading, setIsCheckoutLoading] = useState(false);
  const [billingMessage, setBillingMessage] = useState<string | null>(null);

  // [修正2] AuthUser の state をコンポーネント上部に配置
  const [user, setUser] = useState<AuthUser | null>(() => getStoredUser());
  const [authError, setAuthError] = useState<string | null>(null);

  // 直前にDBへ保存した organized_notes を記録し、変更がないときの無駄なPATCHを防ぐ
  const lastSavedNotesRef = useRef<string>("");

  // 仕込みシートを state に反映する共通関数
  const applySheetToState = useCallback((sheet: PrepSheet) => {
    setCurrentSheetId(sheet.id);
    setTitle(sheet.title);
    setRawInput(sheet.raw_input);
    setOrganizedNotes(sheet.organized_notes);
    lastSavedNotesRef.current = sheet.organized_notes;
    setItems(sheet.items);
  }, []);

  // [修正3] シートを初期状態にリセットする共通関数（新規ユーザー・ログアウト時に使用）
  const resetSheetState = useCallback(() => {
    setCurrentSheetId(null);
    setTitle("Dinner Service Prep");
    setRawInput(SAMPLE_RAW_NOTES);
    setOrganizedNotes("");
    lastSavedNotesRef.current = "";
    setItems([]);
  }, []);

  // [修正4] Billing情報をロードする関数（useCallback でメモ化）
  const loadBilling = useCallback(async () => {
    try {
      const data = await fetchBillingStatus();
      setBilling(data);
    } catch (err) {
      console.error(err);
    }
  }, []);

  // [修正5] 旧 fetchInitialSheet を再利用可能な関数 loadInitialSheet に変更
  const loadInitialSheet = useCallback(async () => {
    setIsLoadingInitial(true);
    setErrorMessage(null);
    try {
      const sheets = await prepApi.listSheets();
      if (sheets.length > 0) {
        applySheetToState(sheets[0]);
      } else {
        resetSheetState();
      }
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to load prep sheets."
      );
    } finally {
      setIsLoadingInitial(false);
    }
  }, [applySheetToState, resetSheetState]);

  // [修正6] 重複していた3つの useEffect を統合（セッション復元 → シート＆Billing取得 → Checkout結果反映）
  useEffect(() => {
    const token = getAccessToken();
    if (!token) {
      setIsLoadingInitial(false);
      return;
    }

    let active = true;
    let checkoutTimer: number | undefined;

    (async () => {
      try {
        const me = await fetchCurrentUser();
        if (!active) return;
        setUser(me);
        await Promise.all([loadInitialSheet(), loadBilling()]);

        // Stripe Checkout からの戻りクエリ処理
        const params = new URLSearchParams(window.location.search);
        const checkoutResult = params.get("checkout");
        if (checkoutResult === "success") {
          setBillingMessage("Checkout completed! Syncing your Pro subscription...");
          checkoutTimer = window.setTimeout(() => {
            if (active) loadBilling();
          }, 1500);
          window.history.replaceState({}, "", window.location.pathname);
        } else if (checkoutResult === "cancel") {
          setBillingMessage("Checkout was canceled.");
          window.history.replaceState({}, "", window.location.pathname);
        }
      } catch {
        if (!active) return;
        clearAuthSession();
        setUser(null);
        setIsLoadingInitial(false);
      }
    })();

    return () => {
      active = false;
      if (checkoutTimer) window.clearTimeout(checkoutTimer);
    };
  }, [loadInitialSheet, loadBilling]);

  // メモ入力 → AI生成 → DB保存
  const handleGenerate = async () => {
    if (!rawInput.trim() || isGenerating) return;

    setIsGenerating(true);
    setErrorMessage(null);

    try {
      const createdSheet = await prepApi.generateSheet({
        title: title.trim() || undefined,
        raw_input: rawInput,
      });
      applySheetToState(createdSheet);
      // [修正7] 生成後に利用回数表示を最新化
      await loadBilling();
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to generate prep checklist."
      );
    } finally {
      setIsGenerating(false);
    }
  };

  // 整理済みメモの編集をDB保存（onBlur で呼ばれる）
  const handleSaveOrganizedNotes = async () => {
    if (!currentSheetId) return;
    if (organizedNotes === lastSavedNotesRef.current) return;

    setIsSavingNotes(true);
    setErrorMessage(null);

    try {
      const updated = await prepApi.updateSheet(currentSheetId, {
        organized_notes: organizedNotes,
      });
      setOrganizedNotes(updated.organized_notes);
      lastSavedNotesRef.current = updated.organized_notes;
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to save organized notes."
      );
    } finally {
      setIsSavingNotes(false);
    }
  };

  // チェック状態の切り替え（楽観的UI更新 + DB永続化）
  const handleToggleItem = async (itemId: number) => {
    const target = items.find((item) => item.id === itemId);
    if (!target) return;

    const nextCompleted = !target.is_completed;
    setErrorMessage(null);

    setItems((prev) =>
      prev.map((item) =>
        item.id === itemId ? { ...item, is_completed: nextCompleted } : item
      )
    );

    try {
      const updatedItem = await prepApi.updateChecklistItem(itemId, {
        is_completed: nextCompleted,
      });
      setItems((prev) =>
        prev.map((item) => (item.id === itemId ? updatedItem : item))
      );
    } catch (err) {
      setItems((prev) =>
        prev.map((item) =>
          item.id === itemId ? { ...item, is_completed: target.is_completed } : item
        )
      );
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to update checklist item."
      );
    }
  };

  // チェックリスト項目の削除（DB削除 + 画面反映）
  const handleDeleteItem = async (itemId: number) => {
    setErrorMessage(null);
    try {
      await prepApi.deleteChecklistItem(itemId);
      setItems((prev) => prev.filter((item) => item.id !== itemId));
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to delete checklist item."
      );
    }
  };

  const handleLoadSample = () => {
    setTitle("Dinner Service Prep");
    setRawInput(SAMPLE_RAW_NOTES);
  };

  const handleUpgradeClick = async () => {
    setIsCheckoutLoading(true);
    setBillingMessage(null);
    try {
      const { checkout_url } = await createCheckoutSession();
      window.location.href = checkout_url;
    } catch (err) {
      setBillingMessage(
        err instanceof Error ? err.message : "Could not start Stripe Checkout."
      );
      setIsCheckoutLoading(false);
    }
  };

  // [修正8] loadPrepSheets() を loadInitialSheet() に変更
  const handleGoogleSuccess = async (credentialResponse: CredentialResponse) => {
    const credential = credentialResponse.credential;
    if (!credential) {
      setAuthError("Google credential was not returned.");
      return;
    }

    setAuthError(null);
    try {
      const res = await loginWithGoogleCredential(credential);
      setUser(res.user);
      await Promise.all([loadInitialSheet(), loadBilling()]);
    } catch (err) {
      setAuthError(
        err instanceof Error ? err.message : "Failed to sign in with Google."
      );
    }
  };

  // [修正9] 存在しない setPrepSheets([]) を削除し、resetSheetState() を使用
  const handleLogout = () => {
    clearAuthSession();
    setUser(null);
    setBilling(null);
    setBillingMessage(null);
    setErrorMessage(null);
    resetSheetState();
  };

  return (
    <div className="min-h-screen bg-stone-100 text-stone-900">
      <header className="bg-white border-b border-stone-200">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between">
          <div>
            <h1 className="text-lg sm:text-xl font-bold tracking-tight text-stone-900">
              Mise & Prep
            </h1>
            <p className="text-xs text-stone-500">
              AI Kitchen Notes & Mise en Place Checklist
            </p>
          </div>
          <div className="flex items-center gap-3">
            {user ? (
              <>
                <span className="text-xs text-stone-600">{user.email}</span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-lg border border-stone-300 px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
                >
                  Sign out
                </button>
              </>
            ) : (
              <GoogleLogin
                onSuccess={handleGoogleSuccess}
                onError={() =>
                  setAuthError("Google login popup was closed or failed.")
                }
              />
            )}
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-6 space-y-4">
        {/* [修正10] authError のアラート表示を追加（TS6133解消＆ログインエラー通知） */}
        {authError && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 flex items-center justify-between gap-4"
          >
            <span>{authError}</span>
            <button
              type="button"
              onClick={() => setAuthError(null)}
              className="text-xs font-semibold underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {errorMessage && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 flex items-center justify-between gap-4"
          >
            <span>{errorMessage}</span>
            <button
              type="button"
              onClick={() => setErrorMessage(null)}
              className="text-xs font-semibold underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* [修正11] 未ログイン時はログイン案内カードを表示 */}
        {!user ? (
          <div className="rounded-xl bg-white border border-stone-200 p-8 text-center space-y-4">
            <h2 className="text-base font-semibold text-stone-900">
              Sign in to manage your prep checklists
            </h2>
            <p className="text-sm text-stone-500">
              Sign in with Google to save your kitchen prep sheets and manage your Pro subscription.
            </p>
            <div className="flex justify-center">
              <GoogleLogin
                onSuccess={handleGoogleSuccess}
                onError={() =>
                  setAuthError("Google login popup was closed or failed.")
                }
              />
            </div>
          </div>
        ) : isLoadingInitial ? (
          <div className="rounded-xl bg-white border border-stone-200 p-8 text-center text-sm text-stone-500">
            Loading prep sheet...
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <div className="lg:col-span-5 space-y-6">
              <PrepInputForm
                title={title}
                rawInput={rawInput}
                isGenerating={isGenerating}
                onTitleChange={setTitle}
                onRawInputChange={setRawInput}
                onGenerate={handleGenerate}
                onLoadSample={handleLoadSample}
              />

              <BillingPanel
                billing={billing}
                isCheckoutLoading={isCheckoutLoading}
                message={billingMessage}
                onUpgrade={handleUpgradeClick}
                onRefresh={loadBilling}
              />
            </div>

            <div className="lg:col-span-7 space-y-6">
              <OrganizedNotesCard
                notes={organizedNotes}
                isSaving={isSavingNotes}
                onChangeNotes={setOrganizedNotes}
                onSaveNotes={handleSaveOrganizedNotes}
              />
              <ChecklistSection
                items={items}
                onToggleItem={handleToggleItem}
                onDeleteItem={handleDeleteItem}
              />
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
