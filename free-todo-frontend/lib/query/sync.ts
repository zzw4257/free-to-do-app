import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { customFetcher } from "@/lib/api/fetcher";
import { queryKeys } from "@/lib/query/keys";

export type SyncAccountStatus = {
	provider: string;
	authorized: boolean;
	enabled: boolean;
	displayName?: string | null;
	scopes: string[];
	expiresAt?: string | null;
	lastError?: string | null;
};

export type SyncRun = {
	id: number;
	provider: string;
	trigger: string;
	status: string;
	startedAt: string;
	finishedAt?: string | null;
	createdCount: number;
	updatedCount: number;
	deletedCount: number;
	conflictCount: number;
	error?: string | null;
};

export type SyncStatus = {
	serverUrl: string;
	identity: string;
	jobEnabled: boolean;
	jobIntervalSeconds: number;
	microsoft: SyncAccountStatus;
	lastRun?: SyncRun | null;
	openConflicts: number;
	todoListId: string;
	calendarId: string;
	lastError?: string | null;
};

export type SyncAuthUrlResponse = {
	authUrl: string;
	state: string;
	scopes: string[];
};

export type SyncConflict = {
	id: number;
	provider: string;
	resourceType: string;
	todoId?: number | null;
	externalId?: string | null;
	localSnapshot?: Record<string, unknown> | null;
	remoteSnapshot?: Record<string, unknown> | null;
	status: string;
	resolution?: string | null;
	createdAt: string;
	updatedAt: string;
	resolvedAt?: string | null;
};

export type SyncConflictListResponse = {
	total: number;
	conflicts: SyncConflict[];
};

export const useSyncStatus = () =>
	useQuery({
		queryKey: queryKeys.sync.status(),
		queryFn: () => customFetcher<SyncStatus>("/api/sync/status"),
		refetchInterval: 15000,
	});

export const useSyncConflicts = (status = "open") =>
	useQuery({
		queryKey: queryKeys.sync.conflicts(status),
		queryFn: () =>
			customFetcher<SyncConflictListResponse>("/api/sync/conflicts", {
				params: { status },
			}),
	});

export const useCreateMicrosoftAuthUrl = () =>
	useMutation({
		mutationFn: () =>
			customFetcher<SyncAuthUrlResponse>("/api/sync/microsoft/auth-url", {
				method: "POST",
				data: {},
			}),
	});

export const useRunSync = () => {
	const queryClient = useQueryClient();
	return useMutation({
		mutationFn: () =>
			customFetcher<SyncRun>("/api/sync/run", {
				method: "POST",
				data: { provider: "microsoft" },
			}),
		onSuccess: () => {
			queryClient.invalidateQueries({ queryKey: queryKeys.sync.all });
			queryClient.invalidateQueries({ queryKey: queryKeys.todos.all });
		},
	});
};

export const useResolveSyncConflict = () => {
	const queryClient = useQueryClient();
	return useMutation({
		mutationFn: ({
			id,
			resolution,
		}: {
			id: number;
			resolution: "local_wins" | "remote_wins" | "ignored";
		}) =>
			customFetcher<SyncConflict>(`/api/sync/conflicts/${id}/resolve`, {
				method: "POST",
				data: { resolution },
			}),
		onSuccess: () => {
			queryClient.invalidateQueries({ queryKey: queryKeys.sync.all });
		},
	});
};
