"use client";

import { ExternalLink, RefreshCw, Server } from "lucide-react";
import { useTranslations } from "next-intl";
import {
	useCreateMicrosoftAuthUrl,
	useRunSync,
	useSyncStatus,
} from "@/lib/query";
import { toastError, toastSuccess } from "@/lib/toast";
import { SettingsSection } from "./SettingsSection";

export function SyncSettingsSection({ loading = false }: { loading?: boolean }) {
	const t = useTranslations("page.settings");
	const { data: status } = useSyncStatus();
	const authMutation = useCreateMicrosoftAuthUrl();
	const runSyncMutation = useRunSync();

	const authorize = async () => {
		try {
			const response = await authMutation.mutateAsync();
			window.open(response.authUrl, "_blank", "noopener,noreferrer");
		} catch (error) {
			toastError(t("syncAuthFailed", { error: errorMessage(error) }));
		}
	};

	const runSync = async () => {
		try {
			await runSyncMutation.mutateAsync();
			toastSuccess(t("syncRunStarted"));
		} catch (error) {
			toastError(t("syncRunFailed", { error: errorMessage(error) }));
		}
	};

	return (
		<SettingsSection
			title={t("syncSettingsTitle")}
			description={t("syncSettingsDescription")}
			searchKeywords={["Microsoft", "Graph", "To Do", "Calendar", "sync"]}
		>
			<div className="space-y-3">
				<div className="flex items-start gap-2 rounded-md bg-muted px-3 py-2 text-sm">
					<Server className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
					<div className="min-w-0">
						<p className="font-medium">{status?.serverUrl ?? "-"}</p>
						<p className="break-all text-xs text-muted-foreground">
							{status?.identity ?? "Admin / ZZW4257"}
						</p>
					</div>
				</div>
				<div className="grid grid-cols-2 gap-2 text-sm">
					<div>
						<p className="text-xs text-muted-foreground">
							{t("syncMicrosoftStatus")}
						</p>
						<p className="font-medium">
							{status?.microsoft.authorized
								? t("syncAuthorized")
								: t("syncNotAuthorized")}
						</p>
					</div>
					<div>
						<p className="text-xs text-muted-foreground">
							{t("syncLastRun")}
						</p>
						<p className="font-medium">
							{status?.lastRun?.finishedAt
								? new Date(status.lastRun.finishedAt).toLocaleString()
								: "-"}
						</p>
					</div>
				</div>
				<div className="flex flex-wrap gap-2">
					<button
						type="button"
						onClick={authorize}
						disabled={loading || authMutation.isPending}
						className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm font-medium transition hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
					>
						<ExternalLink className="h-4 w-4" />
						{t("syncAuthorize")}
					</button>
					<button
						type="button"
						onClick={runSync}
						disabled={
							loading ||
							runSyncMutation.isPending ||
							!status?.microsoft.authorized
						}
						className="inline-flex items-center gap-2 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground transition hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-60"
					>
						<RefreshCw className="h-4 w-4" />
						{t("syncRunNow")}
					</button>
				</div>
			</div>
		</SettingsSection>
	);
}

function errorMessage(error: unknown) {
	return error instanceof Error ? error.message : String(error);
}

