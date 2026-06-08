"use client";

import {
	AlertTriangle,
	CheckCircle2,
	Cloud,
	ExternalLink,
	RefreshCw,
	Server,
	ShieldCheck,
	XCircle,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { PanelHeader } from "@/components/common/layout/PanelHeader";
import {
	useCreateMicrosoftAuthUrl,
	useResolveSyncConflict,
	useRunSync,
	useSyncConflicts,
	useSyncStatus,
} from "@/lib/query";
import { toastError, toastSuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";

export function SyncPanel() {
	const t = useTranslations("syncPanel");
	const { data: status, isLoading, error, refetch } = useSyncStatus();
	const { data: conflictsData } = useSyncConflicts("open");
	const authMutation = useCreateMicrosoftAuthUrl();
	const runSyncMutation = useRunSync();
	const resolveConflictMutation = useResolveSyncConflict();

	const openAuth = async () => {
		try {
			const response = await authMutation.mutateAsync();
			window.open(response.authUrl, "_blank", "noopener,noreferrer");
		} catch (err) {
			toastError(t("authFailed", { error: errorMessage(err) }));
		}
	};

	const runSync = async () => {
		try {
			await runSyncMutation.mutateAsync();
			toastSuccess(t("syncStarted"));
		} catch (err) {
			toastError(t("syncFailed", { error: errorMessage(err) }));
		}
	};

	const resolveConflict = async (id: number) => {
		try {
			await resolveConflictMutation.mutateAsync({
				id,
				resolution: "ignored",
			});
			toastSuccess(t("conflictResolved"));
		} catch (err) {
			toastError(t("conflictResolveFailed", { error: errorMessage(err) }));
		}
	};

	const authorized = Boolean(status?.microsoft.authorized);
	const lastRun = status?.lastRun;
	const conflicts = conflictsData?.conflicts ?? [];

	return (
		<div className="flex h-full flex-col overflow-hidden bg-background text-foreground">
			<PanelHeader
				icon={RefreshCw}
				title={t("title")}
				actions={
					<button
						type="button"
						onClick={() => refetch()}
						className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-muted-foreground transition hover:bg-muted hover:text-foreground"
						title={t("refresh")}
					>
						<RefreshCw className="h-4 w-4" />
					</button>
				}
			/>

			<div className="flex-1 space-y-4 overflow-auto p-4">
				{error && (
					<div className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
						<AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
						<span>{errorMessage(error)}</span>
					</div>
				)}

				<div className="grid grid-cols-1 gap-3">
					<StatusCard
						icon={Server}
						label={t("server")}
						value={status?.serverUrl ?? (isLoading ? t("loading") : "-")}
						detail={status?.identity}
						state="neutral"
					/>
					<StatusCard
						icon={ShieldCheck}
						label={t("microsoft")}
						value={authorized ? t("authorized") : t("notAuthorized")}
						detail={status?.microsoft.displayName || t("serverKeepsToken")}
						state={authorized ? "success" : "warning"}
					/>
					<StatusCard
						icon={Cloud}
						label={t("scheduler")}
						value={
							status?.jobEnabled
								? t("everySeconds", {
										seconds: status.jobIntervalSeconds,
									})
								: t("paused")
						}
						detail={`${t("todoList")}: ${
							status?.todoListId ?? "-"
						} · ${t("calendar")}: ${status?.calendarId ?? "-"}`}
						state={status?.jobEnabled ? "success" : "neutral"}
					/>
				</div>

				<div className="flex flex-wrap gap-2">
					<button
						type="button"
						onClick={openAuth}
						disabled={authMutation.isPending}
						className="inline-flex items-center gap-2 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground transition hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-60"
					>
						<ExternalLink className="h-4 w-4" />
						{t("authorize")}
					</button>
					<button
						type="button"
						onClick={runSync}
						disabled={!authorized || runSyncMutation.isPending}
						className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm font-medium transition hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
					>
						<RefreshCw
							className={cn(
								"h-4 w-4",
								runSyncMutation.isPending && "animate-spin",
							)}
						/>
						{t("runNow")}
					</button>
				</div>

				{status?.lastError && (
					<div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
						{status.lastError}
					</div>
				)}

				<section className="rounded-lg border border-border">
					<div className="border-b border-border px-3 py-2">
						<h3 className="text-sm font-semibold">{t("lastRun")}</h3>
					</div>
					<div className="space-y-2 p-3 text-sm">
						{lastRun ? (
							<>
								<div className="flex items-center justify-between gap-3">
									<span className="text-muted-foreground">{t("status")}</span>
									<span className="font-medium">{lastRun.status}</span>
								</div>
								<div className="flex items-center justify-between gap-3">
									<span className="text-muted-foreground">{t("finishedAt")}</span>
									<span>{formatDate(lastRun.finishedAt || lastRun.startedAt)}</span>
								</div>
								<div className="grid grid-cols-4 gap-2 pt-1">
									<Metric label={t("created")} value={lastRun.createdCount} />
									<Metric label={t("updated")} value={lastRun.updatedCount} />
									<Metric label={t("deleted")} value={lastRun.deletedCount} />
									<Metric label={t("conflicts")} value={lastRun.conflictCount} />
								</div>
							</>
						) : (
							<p className="text-muted-foreground">{t("noRun")}</p>
						)}
					</div>
				</section>

				<section className="rounded-lg border border-border">
					<div className="flex items-center justify-between border-b border-border px-3 py-2">
						<h3 className="text-sm font-semibold">{t("conflictTitle")}</h3>
						<span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
							{conflicts.length}
						</span>
					</div>
					<div className="divide-y divide-border">
						{conflicts.length === 0 ? (
							<p className="p-3 text-sm text-muted-foreground">
								{t("noConflicts")}
							</p>
						) : (
							conflicts.map((conflict) => (
								<div key={conflict.id} className="space-y-2 p-3">
									<div className="flex items-start justify-between gap-3">
										<div>
											<p className="text-sm font-medium">
												{conflict.resourceType}
											</p>
											<p className="text-xs text-muted-foreground">
												#{conflict.id} · todo {conflict.todoId ?? "-"}
											</p>
										</div>
										<button
											type="button"
											onClick={() => resolveConflict(conflict.id)}
											className="rounded-md border border-border px-2 py-1 text-xs transition hover:bg-muted"
										>
											{t("markHandled")}
										</button>
									</div>
									<div className="grid grid-cols-1 gap-2 text-xs md:grid-cols-2">
										<Snapshot title={t("local")} value={conflict.localSnapshot} />
										<Snapshot title={t("remote")} value={conflict.remoteSnapshot} />
									</div>
								</div>
							))
						)}
					</div>
				</section>
			</div>
		</div>
	);
}

function StatusCard({
	icon: Icon,
	label,
	value,
	detail,
	state,
}: {
	icon: typeof Server;
	label: string;
	value: string;
	detail?: string | null;
	state: "success" | "warning" | "neutral";
}) {
	const StateIcon = state === "success" ? CheckCircle2 : state === "warning" ? XCircle : Cloud;
	return (
		<div className="rounded-lg border border-border p-3">
			<div className="flex items-start justify-between gap-3">
				<div className="flex min-w-0 items-start gap-3">
					<Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
					<div className="min-w-0">
						<p className="text-xs text-muted-foreground">{label}</p>
						<p className="truncate text-sm font-semibold">{value}</p>
						{detail && (
							<p className="mt-1 break-all text-xs text-muted-foreground">
								{detail}
							</p>
						)}
					</div>
				</div>
				<StateIcon
					className={cn(
						"h-4 w-4 shrink-0",
						state === "success" && "text-emerald-600",
						state === "warning" && "text-amber-600",
						state === "neutral" && "text-muted-foreground",
					)}
				/>
			</div>
		</div>
	);
}

function Metric({ label, value }: { label: string; value: number }) {
	return (
		<div className="rounded-md bg-muted px-2 py-2 text-center">
			<p className="text-base font-semibold">{value}</p>
			<p className="text-[11px] text-muted-foreground">{label}</p>
		</div>
	);
}

function Snapshot({
	title,
	value,
}: {
	title: string;
	value?: Record<string, unknown> | null;
}) {
	return (
		<div className="rounded-md bg-muted p-2">
			<p className="mb-1 font-medium">{title}</p>
			<pre className="max-h-28 overflow-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-muted-foreground">
				{JSON.stringify(value ?? {}, null, 2)}
			</pre>
		</div>
	);
}

function formatDate(value?: string | null) {
	if (!value) return "-";
	return new Date(value).toLocaleString();
}

function errorMessage(error: unknown) {
	return error instanceof Error ? error.message : String(error);
}

