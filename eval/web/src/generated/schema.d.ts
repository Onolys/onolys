// Generated from the eval backend OpenAPI by npm run gen:api.
export type paths = {
    "/v1/compare/globals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Globals View
         * @description Compare global ratings and evidence for selected sessions and rating IDs.
         */
        get: operations["globals_view_v1_compare_globals_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/line-matches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Line Matches
         * @description Get aligned human-coded turn counts per session, with null for changed transcripts.
         */
        get: operations["line_matches_v1_compare_line_matches_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/line-table": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Line Table
         * @description Get the utterance-level comparison table for supported evaluations.
         */
        get: operations["get_line_table_v1_compare_line_table_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/lines": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Lines
         * @description Get transcript turns and coding disagreements for one session or all available sessions.
         */
        get: operations["lines_v1_compare_lines_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/reasoning": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Reasoning
         * @description Page through coding evidence and eligible human notes, grouped by code or rating.
         */
        get: operations["reasoning_v1_compare_reasoning_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Reports
         * @description List the report tabs and count code definitions for the selected comparison.
         */
        get: operations["list_reports_v1_compare_reports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/reports/{tab_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Report
         * @description Get the selected report tab with computed metrics, coverage, and cohort information.
         */
        get: operations["get_report_v1_compare_reports__tab_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/compare/turn": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Turn Popup
         * @description Get one transcript turn with human codes and model coding evidence where available.
         */
        get: operations["turn_popup_v1_compare_turn_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/datasets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Datasets
         * @description List published datasets and identify catalog entries that could not be loaded.
         */
        get: operations["datasets_v1_datasets_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/datasets/{dataset_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Dataset Detail
         * @description Show the sessions in a published dataset and which have reference labels.
         */
        get: operations["dataset_detail_v1_datasets__dataset_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/datasets/{dataset_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Dataset Preview
         * @description Return an authorized snapshot without creating or enqueueing a run.
         */
        get: operations["dataset_preview_v1_datasets__dataset_id__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/engine/changelog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Engine Changelog
         * @description Get the installed version and release notes with `after` exclusive and `upto` inclusive.
         */
        get: operations["engine_changelog_v1_engine_changelog_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Me */
        get: operations["me_v1_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Options
         * @description List available evaluations, models, and reasoning settings with production defaults.
         */
        get: operations["options_v1_options_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * History
         * @description List all saved runs, newest first, for an allowlisted caller.
         */
        get: operations["history_v1_runs_get"];
        put?: never;
        /**
         * Post Run
         * @description Register one queued run per evaluation and model configuration.
         */
        post: operations["post_run_v1_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Run Detail
         * @description Get a saved run with live unit statuses and progress counts.
         */
        get: operations["run_detail_v1_runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Cancel Run
         * @description Set this run's cancellation flag so the tick can cancel unstarted cells.
         *
         *     Claimed cells can finish. Repeating the request preserves the original cancellation time.
         */
        post: operations["cancel_run_v1_runs__run_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete Run
         * @description Queue deletion of a finished run after its ID is confirmed.
         */
        post: operations["delete_run_v1_runs__run_id__delete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/rerun": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Rerun
         * @description Start a fresh run using the saved model route and original inputs.
         */
        post: operations["rerun_v1_runs__run_id__rerun_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/runs/{run_id}/units/{unit_id}/output": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Unit Output
         * @description Get the stored output for a unit belonging to the requested run.
         */
        get: operations["unit_output_v1_runs__run_id__units__unit_id__output_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/uploads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Upload
         * @description Submit a JSON or plain-text transcript with optional reference labels and a coded span.
         */
        post: operations["upload_v1_uploads_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/uploads/audio": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Audio Upload
         * @description Direct-to-bucket recording upload: avoids Cloud Run's 32 MiB request cap and RAM use.
         *
         *     JSON body: filename, content_type, size, optional change_goal, language, coded_span, gold.
         *     Returns a signed PUT target; the client then calls POST /v1/uploads/{id}/complete.
         */
        post: operations["start_audio_upload_v1_uploads_audio_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/uploads/{upload_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Upload
         * @description Check upload progress, available speakers, and any transcription failure.
         */
        get: operations["get_upload_v1_uploads__upload_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/uploads/{upload_id}/complete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Complete Audio Upload
         * @description After uploading the recording, call this to verify the file and start transcription.
         */
        post: operations["complete_audio_upload_v1_uploads__upload_id__complete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/uploads/{upload_id}/speakers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Pick Speaker
         * @description Choose an observed speaker as the clinician so the transcript is ready for evaluation.
         */
        post: operations["pick_speaker_v1_uploads__upload_id__speakers_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
};
export type webhooks = Record<string, never>;
export type components = {
    schemas: {
        /**
         * Aligned
         * @description The number of human-labeled transcript turns that could be lined up for scoring.
         */
        Aligned: {
            /** Aligned */
            aligned: number;
        };
        /**
         * AudioUploadResponse
         * @description New recording upload state paired with the signed target for transferring the file.
         */
        AudioUploadResponse: {
            error?: components["schemas"]["ErrorDetail"];
            /** Has Gold */
            has_gold: boolean;
            /** Speakers */
            speakers: components["schemas"]["UploadSpeaker"][];
            /**
             * Status
             * @enum {string}
             */
            status: "awaiting_upload" | "ready" | "awaiting_speakers" | "transcribing" | "failed";
            upload: components["schemas"]["UploadTarget"];
            /** Upload Id */
            upload_id: string;
        };
        /**
         * CancelResult
         * @description The run state and recorded cancellation time after a cancellation request.
         */
        CancelResult: {
            /** Cancelled At */
            cancelled_at?: string | null;
            /** Run Id */
            run_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
        };
        /**
         * CellTask
         * @description Queue payload identifying one evaluation cell by its stored document ID.
         */
        CellTask: {
            /** Cell Id */
            cell_id: string;
        };
        /**
         * ChangelogEntry
         * @description A dated release and the changes it introduced.
         */
        ChangelogEntry: {
            /** Date */
            date: string;
            /** Lines */
            lines: components["schemas"]["ChangelogLine"][];
            /** Version */
            version: number;
        };
        /**
         * ChangelogLine
         * @description One release note tagged as an engine or protocol change.
         */
        ChangelogLine: {
            /**
             * Tag
             * @enum {string}
             */
            tag: "Engine" | "Protocol";
            /** Text */
            text: string;
        };
        /**
         * ChangelogResponse
         * @description The installed engine version and the release notes in the requested range.
         */
        ChangelogResponse: {
            /** Entries */
            entries: components["schemas"]["ChangelogEntry"][];
            /** Installed */
            installed: number;
        };
        /**
         * CodedSpan
         * @description Exactly one half-open time (milliseconds) or zero-based turn range.
         */
        CodedSpan: {
            /** End Ms */
            end_ms?: number | null;
            /** End Turn */
            end_turn?: number | null;
            /** Start Ms */
            start_ms?: number | null;
            /** Start Turn */
            start_turn?: number | null;
        } & ({
            end_ms: number;
            end_turn?: null;
            start_ms: number;
            start_turn?: null;
        } | {
            end_ms?: null;
            end_turn: number;
            start_ms?: null;
            start_turn: number;
        });
        /**
         * Combo
         * @description One model configuration combining a model, a tier and a reasoning effort.
         */
        Combo: {
            /** Effort */
            effort: string;
            /** Model */
            model: string;
            /** Tier */
            tier: string;
        };
        /**
         * ComboSelection
         * @description Model, tier, and reasoning effort choices used to fill the run form.
         */
        ComboSelection: {
            /** Efforts */
            efforts: string[];
            /** Models */
            models: string[];
            /** Tiers */
            tiers: string[];
        };
        /**
         * CompareAllLines
         * @description Transcript comparisons for available sessions, with reasons for any sessions omitted.
         */
        CompareAllLines: {
            /** Sessions */
            sessions: components["schemas"]["CompareLines"][];
            /** Unavailable */
            unavailable: components["schemas"]["SessionUnavailable"][];
        };
        /**
         * CompareCombo
         * @description A selected run's display label, recorded engine settings and completion status.
         */
        CompareCombo: {
            /** Combo Key */
            combo_key: string;
            /** Effort */
            effort: string | null;
            /** Engine */
            engine: string;
            /** Engine Version */
            engine_version: number;
            /** Failed Units */
            failed_units: number;
            /** Label */
            label: string;
            /** Model */
            model: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
            /** Tier */
            tier: string | null;
        };
        /**
         * CompareCoverage
         * @description Overall run status and completion counts, including the latest cancellation if any.
         */
        CompareCoverage: {
            /** Cancelled At */
            cancelled_at: string | null;
            /**
             * Eval Status
             * @enum {string}
             */
            eval_status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
            /** Runs Done */
            runs_done: number;
            /** Runs Total */
            runs_total: number;
        };
        /**
         * CompareGlobals
         * @description Session-by-session global rating results for the selected runs and rating items.
         */
        CompareGlobals: {
            /** Sessions */
            sessions: components["schemas"]["GlobalSession"][];
        };
        /**
         * CompareLineMatches
         * @description Per-session counts of human-labeled turns found in the shared coded transcript.
         */
        CompareLineMatches: {
            /** Sessions */
            sessions: components["schemas"]["LineMatch"][];
        };
        /**
         * CompareLineTable
         * @description Session-level agreement results, or an explanation when the table is unavailable.
         */
        CompareLineTable: {
            /** Missing */
            missing?: string;
            /** Rows */
            rows: components["schemas"]["LineAgreementRow"][];
        };
        /**
         * CompareLines
         * @description The session transcript and side-by-side coding results, with disagreements marked by turn.
         */
        CompareLines: {
            /** Combos */
            combos: components["schemas"]["CompareCombo"][];
            coverage: components["schemas"]["CompareCoverage"];
            /** Dataset Notes */
            dataset_notes: string[];
            /** Disagreement */
            disagreement: {
                [key: string]: boolean;
            };
            /** Excluded */
            excluded: components["schemas"]["Exclusion"][];
            globals: components["schemas"]["LineGlobals"];
            gold: components["schemas"]["LineGold"];
            /** Has Human */
            has_human: boolean;
            /** Lanes */
            lanes: {
                [key: string]: components["schemas"]["ModelLane"] | {
                    [key: string]: string[];
                };
            };
            /** Missing */
            missing: string | null;
            pairing: components["schemas"]["ComparePairing"];
            /** Run Ids */
            run_ids: string[];
            /** Session Id */
            session_id: string;
            /** Session Labels */
            session_labels: {
                [key: string]: string;
            };
            /** Turns */
            turns: components["schemas"]["TranscriptTurn"][];
        };
        /**
         * ComparePairing
         * @description Out of all sessions, count those with results for every selected run. For each metric, count
         *     sessions with defined values for the label and each run out of sessions with a human label.
         */
        ComparePairing: {
            /** Of */
            of: number;
            /** Paired */
            paired: number;
        };
        /**
         * CompareReasoning
         * @description One page of saved coding explanations, with a cursor for further results when available.
         */
        CompareReasoning: {
            /** Combos */
            combos: components["schemas"]["CompareCombo"][];
            coverage: components["schemas"]["CompareCoverage"];
            /** Excluded */
            excluded: components["schemas"]["Exclusion"][];
            /** Groups */
            groups: components["schemas"]["ReasoningGroup"][];
            /** Has Human */
            has_human: boolean;
            /** Next Cursor */
            next_cursor: string | null;
            pairing: components["schemas"]["ComparePairing"];
            /** Run Ids */
            run_ids: string[];
            /** Session Labels */
            session_labels: {
                [key: string]: string;
            };
        };
        /**
         * CompareTurn
         * @description The selected transcript turn with its human annotation and coding details for each run.
         */
        CompareTurn: {
            /** Combos */
            combos: {
                [key: string]: components["schemas"]["PopupLane"];
            };
            /** Context */
            context?: components["schemas"]["TranscriptTurn"][];
            coverage: components["schemas"]["CompareCoverage"];
            /** Excluded */
            excluded: components["schemas"]["Exclusion"][];
            /** Has Human */
            has_human: boolean;
            human: components["schemas"]["HumanCodes"] | null;
            /** Missing */
            missing: string | null;
            pairing: components["schemas"]["ComparePairing"];
            /** Run Ids */
            run_ids: string[];
            /** Session Id */
            session_id: string;
            /** Session Labels */
            session_labels: {
                [key: string]: string;
            };
            /** Text */
            text: string;
            /** Turn Id */
            turn_id: string;
        };
        /**
         * CreatedRun
         * @description A newly saved run for one evaluation and model configuration.
         */
        CreatedRun: {
            /** Combo Key */
            combo_key: string;
            /** Engine */
            engine: string;
            /** Run Id */
            run_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
        };
        /**
         * DatasetDetail
         * @description Published manifest metadata with label availability for each session.
         */
        DatasetDetail: {
            /** Dataset Id */
            dataset_id: string;
            /** Label Scheme */
            label_scheme?: string | null;
            /** Labels Summary */
            labels_summary?: string | null;
            /**
             * Language
             * @default en
             */
            language?: string;
            /** License Note */
            license_note: string;
            /** Miti Version */
            miti_version: ("4.2.1" | "4.2" | "4.0") | null;
            /** Overlaps With */
            overlaps_with?: components["schemas"]["DatasetOverlap"][];
            /** Sessions */
            sessions: components["schemas"]["DatasetSession"][];
            /** Source Files */
            source_files?: string[];
            /**
             * Source Format
             * @default pdf
             */
            source_format?: string;
            /** Source Media */
            source_media: ("audio" | "video" | "transcript")[];
            /** Source Page */
            source_page: string;
            /** Title */
            title: string;
            /** Transcript Origin */
            transcript_origin?: ("human" | "auto_captions") | null;
        };
        /**
         * DatasetError
         * @description A dataset entry the catalog could not load, with a safe failure reason.
         */
        DatasetError: {
            /** Dataset Id */
            dataset_id: string;
            /** Reason */
            reason: string;
        };
        /**
         * DatasetInput
         * @description A reference dataset and the sessions selected from its manifest.
         */
        DatasetInput: {
            /** Dataset Id */
            dataset_id: string;
            /** Session Ids */
            session_ids: string[];
        };
        /**
         * DatasetListResponse
         * @description Published datasets alongside individual entries that could not be loaded.
         */
        DatasetListResponse: {
            /** Datasets */
            datasets: components["schemas"]["DatasetMetadata"][];
            /**
             * Errors
             * @default []
             */
            errors?: components["schemas"]["DatasetError"][];
        };
        /** DatasetMetadata */
        DatasetMetadata: {
            /** Dataset Id */
            dataset_id: string;
            /** Label Scheme */
            label_scheme?: string | null;
            /** Labels Summary */
            labels_summary?: string | null;
            /**
             * Language
             * @default en
             */
            language?: string;
            /** License Note */
            license_note: string;
            /** Miti Version */
            miti_version: ("4.2.1" | "4.2" | "4.0") | null;
            /** Overlaps With */
            overlaps_with?: components["schemas"]["DatasetOverlap"][];
            /** Session Count */
            session_count: number;
            /** Source Media */
            source_media: ("audio" | "video" | "transcript")[];
            /** Source Page */
            source_page: string;
            /** Supported Tasks */
            supported_tasks: ("coding" | "clinician_detection")[];
            /** Title */
            title: string;
            /** Transcript Origin */
            transcript_origin?: ("human" | "auto_captions") | null;
        };
        /**
         * DatasetOverlap
         * @description Another dataset that shares interviews with this one.
         */
        DatasetOverlap: {
            /** Dataset Id */
            dataset_id: string;
            /** Note */
            note: string;
        };
        /**
         * DatasetPreview
         * @description Published sample recording and transcript, where available.
         */
        DatasetPreview: {
            recording: components["schemas"]["PreviewRecording"] | null;
            transcript: components["schemas"]["PreviewTranscript"] | null;
        };
        /**
         * DatasetSession
         * @description Manifest entry with its reference labels and run availability.
         */
        DatasetSession: {
            /** Audio Url */
            audio_url?: string | null;
            /** Change Goal */
            change_goal: string;
            /**
             * Change Goal Source
             * @enum {string}
             */
            change_goal_source: "header" | "curated";
            /** Clinician Labels */
            clinician_labels: string[];
            /** Code Header */
            code_header: string | null;
            coded_span: components["schemas"]["CodedSpan"] | null;
            /** Coded Url */
            coded_url?: string | null;
            /** Has Gold */
            has_gold: boolean;
            /** Notes */
            notes: string;
            pdf_layout?: components["schemas"]["PDFLayout"];
            /** Session Id */
            session_id: string;
            /** Source Media */
            source_media?: ("audio" | "video" | "transcript")[] | null;
            /** Supported Tasks */
            supported_tasks: ("coding" | "clinician_detection")[];
            /** Title */
            title: string;
            uncoded_pdf_layout?: components["schemas"]["PDFLayout"];
            /** Uncoded Url */
            uncoded_url?: string | null;
        };
        /**
         * DeleteRequest
         * @description Confirm which saved run to delete by repeating its ID.
         */
        DeleteRequest: {
            /** Confirm Run Id */
            confirm_run_id: string;
        };
        /**
         * DuplicateMatch
         * @description A duplicate warning with the existing runs that match the launch.
         */
        DuplicateMatch: {
            /**
             * Code
             * @constant
             */
            code: "conflict";
            /** Matches */
            matches: components["schemas"]["DuplicateRun"][];
            /** Message */
            message: string;
        };
        /**
         * DuplicateRun
         * @description A visible active or completed run matching the requested execution settings.
         */
        DuplicateRun: {
            /** Combo Key */
            combo_key: string;
            /** Created At */
            created_at: string;
            /** Engine */
            engine: string;
            /** Engine Version */
            engine_version: number;
            /** Run Id */
            run_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "done" | "queued" | "running";
        };
        /**
         * DuplicateRunsResponse
         * @description A conflict response listing the runs that already use the requested settings.
         */
        DuplicateRunsResponse: {
            error: components["schemas"]["DuplicateMatch"];
        };
        /**
         * EngineOption
         * @description Evaluation available for a run, with its protocol version and required model kind.
         */
        EngineOption: {
            /** Config */
            config?: string | null;
            /** Engine */
            engine: string;
            /** Id */
            id: string;
            /** Label */
            label: string;
            /**
             * Model Kind
             * @enum {string}
             */
            model_kind: "chat" | "classifier";
            /** Note */
            note?: string | null;
            /**
             * Prod
             * @default false
             */
            prod?: boolean;
            /** Version */
            version?: string | null;
        };
        /**
         * ErrorDetail
         * @description Public registry code and message for an Eval failure.
         */
        ErrorDetail: {
            /** Code */
            code: string;
            /** Message */
            message: string;
        };
        /**
         * ErrorResponse
         * @description Eval's HTTP error envelope.
         */
        ErrorResponse: {
            error: components["schemas"]["ErrorDetail"];
        };
        /**
         * Evidence
         * @description An excerpt tied to the transcript turn supporting a code or rating.
         */
        Evidence: {
            /** Quote */
            quote: string;
            /** Turn Id */
            turn_id: string;
        };
        /**
         * Exclusion
         * @description Why a session or repeat was omitted from a comparison or a specific metric.
         */
        Exclusion: {
            /** Combo Key */
            combo_key: string | null;
            /** Failed Code */
            failed_code?: string;
            /** Metric */
            metric?: string;
            /** Reason */
            reason: string;
            /** Repeat */
            repeat?: number;
            /** Session Id */
            session_id: string;
        };
        /**
         * GlobalReason
         * @description Evidence for a saved global rating, with an explanation when the engine supports it.
         */
        GlobalReason: {
            /** Evidence */
            evidence: components["schemas"]["Evidence"][];
            /** Reason */
            reason?: string;
            /** Withheld */
            withheld?: boolean;
        };
        /**
         * GlobalRepeat
         * @description Global ratings and tips from one repeat, or a reason the output is unavailable.
         */
        GlobalRepeat: {
            /** Globals */
            globals: {
                [key: string]: number;
            };
            na?: components["schemas"]["NA"];
            /** Reasons */
            reasons: {
                [key: string]: components["schemas"]["GlobalReason"];
            };
            /** Repeat */
            repeat: number;
            /** Tips */
            tips: components["schemas"]["Tip"][];
        };
        /**
         * GlobalSession
         * @description A session's human global ratings and the saved repeats for each selected run.
         */
        GlobalSession: {
            /** Human */
            human: {
                [key: string]: number;
            };
            /** Runs */
            runs: {
                [key: string]: components["schemas"]["GlobalRepeat"][];
            };
            /** Session Id */
            session_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /**
         * HumanCodes
         * @description Human-assigned codes for one transcript turn, with any annotation.
         */
        HumanCodes: {
            /** Codes */
            codes: string[];
            /** Note */
            note: string | null;
        };
        /**
         * HumanNote
         * @description A human coder's note attached to one turn in the source session.
         */
        HumanNote: {
            /** Note */
            note: string;
            /** Session Id */
            session_id: string;
            /** Turn Id */
            turn_id: string;
        };
        /**
         * InputRef
         * @description The source of the transcripts for a run, either dataset sessions or a saved upload.
         */
        InputRef: {
            /** Dataset Id */
            dataset_id?: string | null;
            /** Session Ids */
            session_ids?: string[] | null;
            /** Upload Id */
            upload_id?: string | null;
        };
        /**
         * LabelCoverage
         * @description Which counts, ratings and turn annotations the dataset covers.
         */
        LabelCoverage: {
            /** Counts */
            counts: string[];
            /** Globals */
            globals: string[];
            /** Line Labels */
            line_labels: boolean;
        };
        /**
         * LaneReason
         * @description Saved evidence for a model-assigned code, with rationale text when supported.
         */
        LaneReason: {
            /** Code */
            code: string;
            /** Quote */
            quote: string | null;
            /** Rationale */
            rationale?: string;
            /** Withheld */
            withheld?: boolean;
        };
        /**
         * LaunchResult
         * @description The runs created together from one selection of evaluations and model configurations.
         */
        LaunchResult: {
            /** Launch Id */
            launch_id: string;
            /** Runs */
            runs: components["schemas"]["CreatedRun"][];
        };
        /**
         * LineAgreementCell
         * @description A run's agreement score on aligned turns in one session, or why the score is unavailable.
         */
        LineAgreementCell: {
            /** Aligned */
            aligned: number;
            na?: components["schemas"]["NA"];
            /** Value */
            value: number | null;
        };
        /**
         * LineAgreementRow
         * @description One session's aligned human labels and the agreement results for each selected run.
         */
        LineAgreementRow: {
            human: components["schemas"]["Aligned"];
            /** Runs */
            runs: {
                [key: string]: components["schemas"]["LineAgreementCell"];
            };
            /** Session Id */
            session_id: string;
        };
        /**
         * LineGlobals
         * @description Human reference ratings and model ratings by run and repeat for one session.
         */
        LineGlobals: {
            /** Combos */
            combos: {
                [key: string]: {
                    [key: string]: number;
                }[];
            };
            /** Human */
            human: {
                [key: string]: number;
            };
        };
        /**
         * LineGold
         * @description Human reference labels for a session, including any supplied turn annotations.
         */
        LineGold: {
            coded_span?: components["schemas"]["CodedSpan"] | null;
            /** Counts */
            counts: {
                [key: string]: number;
            };
            /** Globals */
            globals: {
                [key: string]: number;
            };
            /** Quality Label */
            quality_label: string | null;
            /** Utterance Codes */
            utterance_codes: components["schemas"]["LineLabel"][] | null;
        };
        /**
         * LineLabel
         * @description A human coder's annotation keyed to the corresponding transcript turn.
         */
        LineLabel: {
            /** Codes */
            codes: string[];
            /** Note */
            note: string | null;
            /** Turn Id */
            turn_id: string;
        };
        /**
         * LineMatch
         * @description How many human-labeled turns align with the shared coded transcript for a session.
         */
        LineMatch: {
            /** Matched Lines */
            matched_lines: number | null;
            /** Session Id */
            session_id: string;
        };
        /**
         * ModelLane
         * @description One run's turn-by-turn codes and evidence across the repeats available for a session.
         */
        ModelLane: {
            /** Missing */
            missing: string | null;
            /** N */
            n: number;
            /** Reasons */
            reasons: {
                [key: string]: components["schemas"]["LaneReason"][][];
            };
            /** Repeat Indices */
            repeat_indices: number[];
            /** Repeats */
            repeats: number;
            /** Supports Reasons */
            supports_reasons: boolean;
            /** Turns */
            turns: {
                [key: string]: string[][];
            };
        };
        /**
         * ModelOption
         * @description Configured model with token limits and the provider tiers available for runs.
         */
        ModelOption: {
            /** Context Tokens */
            context_tokens: number;
            /** Id */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "chat" | "classifier";
            /** Label */
            label: string;
            /** Max Output Tokens */
            max_output_tokens: number;
            /** Tiers */
            tiers: components["schemas"]["TierOption"][];
        };
        /**
         * NA
         * @description A reason a value could not be computed or displayed for the selection.
         */
        NA: {
            /** Reason */
            reason: string;
        };
        /**
         * Ok
         * @description The success acknowledgment for health and identity probes.
         */
        Ok: {
            /**
             * Status
             * @constant
             */
            status: "ok";
        };
        /**
         * OptionsResponse
         * @description Evaluation and model choices with the recommended starting selection.
         */
        OptionsResponse: {
            defaults: components["schemas"]["SelectionDefaults"];
            /** Engines */
            engines: components["schemas"]["EngineOption"][];
            /** Models */
            models: components["schemas"]["ModelOption"][];
            /** Tasks */
            tasks: components["schemas"]["TaskOption"][];
        };
        /**
         * PDFLayout
         * @description Per-source coordinate quirks; omitted values use detected column headers.
         */
        PDFLayout: {
            /** Code X */
            code_x?: number | null;
            /** Footer Height */
            footer_height?: number | null;
            /** Header Bottom */
            header_bottom?: number | null;
            /** Notes X */
            notes_x?: number | null;
            /** Number Aliases */
            number_aliases?: {
                [key: string]: number;
            } | null;
            /** Number X */
            number_x?: number | null;
            /** Speaker X */
            speaker_x?: number | null;
            /** Text X */
            text_x?: number | null;
        };
        /**
         * PopupLane
         * @description One run's codes, rationale excerpts and human agreement for the selected transcript turn.
         */
        PopupLane: {
            agree: components["schemas"]["TurnAgreement"] | null;
            /** Codes */
            codes: string[][];
            /** Missing */
            missing: string | null;
            /** Rationales */
            rationales: components["schemas"]["Snippet"][];
        };
        /**
         * PreviewRecording
         * @description A short-lived player URL and the title of its source session.
         */
        PreviewRecording: {
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /**
         * PreviewTranscript
         * @description One bounded excerpt from a published transcript.
         */
        PreviewTranscript: {
            /** Title */
            title: string;
            /** Turns */
            turns: components["schemas"]["PreviewTurn"][];
        };
        /**
         * PreviewTurn
         * @description Published transcript text and the human behavior codes for this turn, if labeled.
         */
        PreviewTurn: {
            /** Codes */
            codes: ("gi" | "persuade" | "persuade_permission" | "question" | "sr" | "cr" | "affirm" | "seek_collab" | "emphasize_autonomy" | "confront")[] | null;
            /** Id */
            id: string;
            /** Role */
            role: ("clinician" | "client") | null;
            /** Speaker */
            speaker: string;
            /** Text */
            text: string;
            /** Truncated */
            truncated: boolean;
        };
        /**
         * Progress
         * @description Completed work out of all planned units for the selected runs.
         */
        Progress: {
            /** Done Units */
            done_units: number;
            /** Total Units */
            total_units: number;
        };
        /**
         * ReasoningGroup
         * @description Saved coding explanations and any human annotations grouped under one code.
         */
        ReasoningGroup: {
            /** Code */
            code: string;
            /** Human Notes */
            human_notes?: components["schemas"]["HumanNote"][];
            /** Snippets */
            snippets: components["schemas"]["Snippet"][];
        };
        /**
         * Report
         * @description One requested report tab with its metric sections and the context needed to read them.
         */
        Report: {
            meta: components["schemas"]["ReportMeta"];
            /** Sections */
            sections: components["schemas"]["ReportSection"][];
            /** Title */
            title: string;
        };
        /** ReportChart */
        ReportChart: {
            /** Use */
            use: string;
            /** With */
            with: {
                [key: string]: unknown;
            };
        };
        /**
         * ReportCode
         * @description A coding category's display label and definition for interpreting report results.
         */
        ReportCode: {
            /** Definition */
            definition: string;
            /** Id */
            id: string;
            /** Label */
            label: string;
        };
        /**
         * ReportHeader
         * @description Dataset, progress and label coverage details shown above the report's metric sections.
         */
        ReportHeader: {
            coverage: components["schemas"]["CompareCoverage"];
            /** Dataset Id */
            dataset_id: string | null;
            label_coverage: components["schemas"]["LabelCoverage"] | null;
            /** Line Sessions */
            line_sessions?: components["schemas"]["LineMatch"][];
            /** Name */
            name: string | null;
            pairing: components["schemas"]["ComparePairing"];
            progress: components["schemas"]["Progress"];
            /** Repeats */
            repeats: number;
            /** Sessions */
            sessions: number;
        };
        /**
         * ReportMeta
         * @description Report-level comparison context, including the run selection and metric cohorts.
         */
        ReportMeta: {
            /** Cohorts */
            cohorts: {
                [key: string]: components["schemas"]["ComparePairing"];
            };
            /** Combos */
            combos: components["schemas"]["CompareCombo"][];
            coverage: components["schemas"]["CompareCoverage"];
            /** Excluded */
            excluded: components["schemas"]["Exclusion"][];
            /** Has Human */
            has_human: boolean;
            header: components["schemas"]["ReportHeader"];
            pairing: components["schemas"]["ComparePairing"];
            /** Run Ids */
            run_ids: string[];
            /** Session Labels */
            session_labels: {
                [key: string]: string;
            };
        };
        /**
         * ReportRow
         * @description One metric result for a run, with its sample size and any reason a value is unavailable.
         */
        ReportRow: {
            /** Best */
            best: boolean;
            /** Combo */
            combo: string;
            /** Extra */
            extra: {
                [key: string]: unknown;
            };
            /** Item */
            item: string | null;
            /** Metric */
            metric: string;
            /** N */
            n: number;
            na: components["schemas"]["NA"] | null;
            /** Of */
            of: number;
            /** Repeats */
            repeats: number;
            /** Session */
            session: string | null;
            /** Value */
            value: number | null;
        };
        /**
         * ReportSection
         * @description A report's chart and metric rows, with cohort details and explanatory notes when supplied.
         */
        ReportSection: {
            /** Caption */
            caption: string;
            chart: components["schemas"]["ReportChart"];
            cohort: components["schemas"]["ComparePairing"] | null;
            /** Collapsed */
            collapsed: boolean;
            /** Id */
            id: string;
            /** Notes */
            notes: string[];
            /** Rows */
            rows: components["schemas"]["ReportRow"][];
            /** Title */
            title: string;
        };
        /**
         * ReportSummary
         * @description A report tab's display title and the identifier clients use to request its contents.
         */
        ReportSummary: {
            /** Id */
            id: string;
            /** Title */
            title: string;
        };
        /**
         * Reports
         * @description The available report tabs and code definitions for the selected evaluation.
         */
        Reports: {
            /** Codes */
            codes: components["schemas"]["ReportCode"][];
            /** Evaluation */
            evaluation: string;
            /** Tabs */
            tabs: components["schemas"]["ReportSummary"][];
        };
        /**
         * RerunRequest
         * @description Optionally replace the display name when creating a run from saved inputs.
         */
        RerunRequest: {
            /** Name */
            name?: string | null;
        };
        /**
         * RerunResult
         * @description A fresh run and its launch ID, created from a saved configuration.
         */
        RerunResult: {
            /** Combo Key */
            combo_key: string;
            /** Engine */
            engine: string;
            /** Launch Id */
            launch_id: string;
            /** Run Id */
            run_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
        };
        /**
         * RunDetail
         * @description A saved run with its per-unit progress and results summary.
         */
        RunDetail: {
            /** Can Manage */
            can_manage: boolean;
            /** Cancel Requested */
            cancel_requested?: boolean | null;
            /** Cancelled At */
            cancelled_at?: string | null;
            /** Cancelled Units */
            cancelled_units: number;
            /** Change Goal */
            change_goal?: string | null;
            coded_span?: components["schemas"]["CodedSpan"] | null;
            combo: components["schemas"]["Combo"];
            /** Combo Key */
            combo_key: string;
            /** Completed Units */
            completed_units: number;
            /** Cost Usd Est */
            cost_usd_est: number | null;
            /** Created At */
            created_at: string;
            /** Created By */
            created_by?: string | null;
            /** Creator Key */
            creator_key?: string | null;
            /** Delete Error */
            delete_error?: string | null;
            /** Description */
            description?: string | null;
            /** Done Units */
            done_units: number;
            /** Engine */
            engine: string;
            /** Engine Git Sha */
            engine_git_sha: string;
            /** Engine Version */
            engine_version: number;
            /** Error Code */
            error_code: string | null;
            /** Eval Git Sha */
            eval_git_sha: string;
            /** Failed Units */
            failed_units: number;
            /** Input */
            input: components["schemas"]["DatasetInput"] | components["schemas"]["UploadInput"];
            /** Language */
            language?: string | null;
            /** Launch Id */
            launch_id: string;
            /** Name */
            name?: string | null;
            /** Protocol Version */
            protocol_version?: string | null;
            /** Queued Units */
            queued_units?: number;
            /**
             * Repeats
             * @enum {integer}
             */
            repeats: 1 | 3;
            /** Run Id */
            run_id: string;
            /** Running Units */
            running_units?: number;
            /** Session Count */
            session_count: number;
            /** Session Set Hash */
            session_set_hash: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
            /**
             * Task
             * @enum {string}
             */
            task: "coding" | "clinician_detection";
            /** Total Units */
            total_units: number;
            /** Units */
            units: components["schemas"]["RunUnit"][];
            /** Unpriced Units */
            unpriced_units: number;
            usage: components["schemas"]["Usage"];
        };
        /**
         * RunHistory
         * @description The complete run directory ordered by creation time.
         */
        RunHistory: {
            /** Runs */
            runs: components["schemas"]["RunSummary"][];
        };
        /**
         * RunRequest
         * @description Inputs and execution choices used to create a launch of evaluation runs.
         */
        RunRequest: {
            /**
             * Allow Duplicates
             * @default false
             */
            allow_duplicates?: boolean;
            /** Change Goal */
            change_goal?: string | null;
            coded_span?: components["schemas"]["CodedSpan"] | null;
            /** Description */
            description?: string | null;
            /**
             * Engines
             * @description Evaluations to run; required for coding and empty for clinician detection.
             */
            engines?: string[];
            input: components["schemas"]["InputRef"];
            /** Language */
            language?: string | null;
            /** Name */
            name?: string | null;
            /**
             * Repeats
             * @description Number of repetitions: 1 or 3.
             * @default 1
             * @enum {integer}
             */
            repeats?: 1 | 3;
            selection?: components["schemas"]["Selection"];
            /**
             * Task
             * @enum {string}
             */
            task: "coding" | "clinician_detection";
        };
        /**
         * RunSummary
         * @description The saved configuration and progress shown in run history.
         */
        RunSummary: {
            /** Can Manage */
            can_manage: boolean;
            /** Cancel Requested */
            cancel_requested?: boolean | null;
            /** Cancelled At */
            cancelled_at?: string | null;
            /** Cancelled Units */
            cancelled_units: number;
            /** Change Goal */
            change_goal?: string | null;
            coded_span?: components["schemas"]["CodedSpan"] | null;
            combo: components["schemas"]["Combo"];
            /** Combo Key */
            combo_key: string;
            /** Completed Units */
            completed_units: number;
            /** Cost Usd Est */
            cost_usd_est: number | null;
            /** Created At */
            created_at: string;
            /** Created By */
            created_by?: string | null;
            /** Creator Key */
            creator_key?: string | null;
            /** Delete Error */
            delete_error?: string | null;
            /** Description */
            description?: string | null;
            /** Done Units */
            done_units: number;
            /** Engine */
            engine: string;
            /** Engine Git Sha */
            engine_git_sha: string;
            /** Engine Version */
            engine_version: number;
            /** Error Code */
            error_code: string | null;
            /** Eval Git Sha */
            eval_git_sha: string;
            /** Failed Units */
            failed_units: number;
            /** Input */
            input: components["schemas"]["DatasetInput"] | components["schemas"]["UploadInput"];
            /** Language */
            language?: string | null;
            /** Launch Id */
            launch_id: string;
            /** Name */
            name?: string | null;
            /** Protocol Version */
            protocol_version?: string | null;
            /** Queued Units */
            queued_units?: number;
            /**
             * Repeats
             * @enum {integer}
             */
            repeats: 1 | 3;
            /** Run Id */
            run_id: string;
            /** Running Units */
            running_units?: number;
            /** Session Count */
            session_count: number;
            /** Session Set Hash */
            session_set_hash: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
            /**
             * Task
             * @enum {string}
             */
            task: "coding" | "clinician_detection";
            /** Total Units */
            total_units: number;
            /** Unpriced Units */
            unpriced_units: number;
            usage: components["schemas"]["Usage"];
        };
        /**
         * RunUnit
         * @description The progress and available results for one planned session repeat.
         */
        RunUnit: {
            /** Attempt */
            attempt?: number;
            combo: components["schemas"]["Combo"];
            /** Combo Key */
            combo_key: string;
            /** Cost Usd Est */
            cost_usd_est?: number | null;
            /** Ended */
            ended?: string | null;
            /** Engine */
            engine: string;
            /** Error Code */
            error_code: string | null;
            /** Final */
            final?: boolean;
            /** Output */
            output?: unknown;
            /** Repeat */
            repeat: number;
            /** Run Id */
            run_id?: string | null;
            /** Run Info */
            run_info?: {
                [key: string]: unknown;
            } | null;
            scores?: components["schemas"]["Scores"] | null;
            /** Session Id */
            session_id: string;
            /** Stage */
            stage?: string;
            /** Started */
            started?: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled";
            /** Unit Id */
            unit_id: string;
            /** Warnings */
            warnings?: string[];
        };
        /**
         * SavedRun
         * @description The identity and current state of a persisted evaluation run.
         */
        SavedRun: {
            /** Run Id */
            run_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed" | "cancelled" | "partial" | "deleting";
        };
        /**
         * Scores
         * @description Adapter boundary for complete counts and globals.
         */
        Scores: {
            /** Counts */
            counts: {
                [key: string]: number;
            };
            /** Globals */
            globals: {
                [key: string]: number;
            };
        };
        /**
         * Selection
         * @description The models, tiers and reasoning efforts to expand into run configurations.
         */
        Selection: {
            /** Efforts */
            efforts?: string[];
            /** Models */
            models?: string[];
            /** Tiers */
            tiers?: string[];
        };
        /**
         * SelectionDefaults
         * @description Production evaluation and model selection used to prefill a new run.
         */
        SelectionDefaults: {
            /** Engines */
            engines: string[];
            /** Label */
            label: string;
            selection: components["schemas"]["ComboSelection"];
        };
        /**
         * SessionUnavailable
         * @description Why a session could not be included in the transcript comparison.
         */
        SessionUnavailable: {
            /** Reason */
            reason: string;
            /** Session Id */
            session_id: string;
        };
        /**
         * Snippet
         * @description An excerpt or rationale shown for a specific session, run and repeat.
         */
        Snippet: {
            /** Combo Key */
            combo_key: string;
            /** Evidence */
            evidence?: components["schemas"]["Evidence"][];
            /** Quote */
            quote?: string | null;
            /** Quote Verified */
            quote_verified?: boolean;
            /** Rationale */
            rationale: string;
            /** Repeat */
            repeat: number;
            /** Session Id */
            session_id: string;
            /** Turn Id */
            turn_id?: string;
            /** Withheld */
            withheld: boolean;
        };
        /**
         * TaskOption
         * @description Run kind with the evaluations it takes and the model kinds it accepts.
         */
        TaskOption: {
            /** Engines */
            engines: string[];
            /**
             * Id
             * @enum {string}
             */
            id: "coding" | "clinician_detection";
            /** Label */
            label: string;
            /** Model Kinds */
            model_kinds: ("chat" | "classifier")[];
        };
        /**
         * TierOption
         * @description Provider tier with selectable reasoning efforts and its default choice.
         */
        TierOption: {
            /** Default Effort */
            default_effort: string;
            /** Efforts */
            efforts: string[];
            /** Id */
            id: string;
        };
        /**
         * Tip
         * @description A ranked suggestion grounded in one excerpt, with alternative wording to try.
         */
        Tip: {
            /** Alternative */
            alternative: string;
            /** Item Id */
            item_id: string;
            /** Observation */
            observation: string;
            quote: components["schemas"]["TipQuote"];
            /** Rank */
            rank: number;
            /** Title */
            title?: string | null;
            /** Why It Matters */
            why_it_matters: string;
        };
        /**
         * TipQuote
         * @description The transcript excerpt that anchors a suggestion for the next session.
         */
        TipQuote: {
            /** End */
            end: number;
            /** Start */
            start: number;
            /** Text */
            text: string;
            /** Turn Id */
            turn_id: string;
        };
        /**
         * TranscriptTurn
         * @description A speaker's contribution inside the displayed coded span, with timing when available.
         */
        TranscriptTurn: {
            /** End Ms */
            end_ms?: number | null;
            /** Id */
            id: string;
            /** Is Clinician */
            is_clinician: boolean;
            /** Speaker */
            speaker: string;
            /** Start Ms */
            start_ms?: number | null;
            /** Text */
            text: string;
        };
        /**
         * TurnAgreement
         * @description Matching repeats out of all available repeats, counting only human-labeled codes.
         */
        TurnAgreement: {
            /** K */
            k: number;
            /** R */
            r: number;
        };
        /**
         * UploadInput
         * @description A saved upload used as the only session for a run.
         */
        UploadInput: {
            /** Upload Id */
            upload_id: string;
        };
        /**
         * UploadResponse
         * @description Progress and speaker choices for a transcript or recording upload.
         */
        UploadResponse: {
            error?: components["schemas"]["ErrorDetail"];
            /** Has Gold */
            has_gold: boolean;
            /** Speakers */
            speakers: components["schemas"]["UploadSpeaker"][];
            /**
             * Status
             * @enum {string}
             */
            status: "awaiting_upload" | "ready" | "awaiting_speakers" | "transcribing" | "failed";
            /** Upload Id */
            upload_id: string;
        };
        /**
         * UploadSpeaker
         * @description Observed speaker label and sample turns that help identify the clinician.
         */
        UploadSpeaker: {
            /** Samples */
            samples: string[];
            /** Speaker */
            speaker: string;
        };
        /**
         * UploadTarget
         * @description Signed destination, HTTP method, and headers for a direct recording transfer.
         */
        UploadTarget: {
            /** Headers */
            headers: {
                [key: string]: string;
            };
            /** Method */
            method: string;
            /** Url */
            url: string;
        };
        /**
         * Usage
         * @description Token counts for completed work, with call count and cost when available.
         */
        Usage: {
            /** Calls */
            calls?: number;
            /** Cost Usd */
            cost_usd?: number | null;
            /** Input Tokens */
            input_tokens: number;
            /** Output Tokens */
            output_tokens: number;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
};
export type $defs = Record<string, never>;
export interface operations {
    globals_view_v1_compare_globals_get: {
        parameters: {
            query?: {
                session?: string | null;
                globals?: string | null;
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareGlobals"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    line_matches_v1_compare_line_matches_get: {
        parameters: {
            query?: {
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareLineMatches"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_line_table_v1_compare_line_table_get: {
        parameters: {
            query?: {
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareLineTable"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lines_v1_compare_lines_get: {
        parameters: {
            query?: {
                session?: string | null;
                model_codes?: boolean;
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareLines"] | components["schemas"]["CompareAllLines"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reasoning_v1_compare_reasoning_get: {
        parameters: {
            query?: {
                code?: string | null;
                combo?: string | null;
                session?: string | null;
                kind?: string | null;
                cursor?: string | null;
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareReasoning"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_reports_v1_compare_reports_get: {
        parameters: {
            query?: {
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Reports"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_report_v1_compare_reports__tab_id__get: {
        parameters: {
            query?: {
                runs?: string;
            };
            header?: never;
            path: {
                tab_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Report"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    turn_popup_v1_compare_turn_get: {
        parameters: {
            query: {
                session: string;
                turn_id: string;
                model_codes?: boolean;
                include_context?: boolean;
                runs?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CompareTurn"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    datasets_v1_datasets_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DatasetListResponse"];
                };
            };
        };
    };
    dataset_detail_v1_datasets__dataset_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                dataset_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DatasetDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    dataset_preview_v1_datasets__dataset_id__preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                dataset_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DatasetPreview"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    engine_changelog_v1_engine_changelog_get: {
        parameters: {
            query: {
                after: number;
                upto: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChangelogResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    me_v1_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Ok"];
                };
            };
        };
    };
    options_v1_options_get: {
        parameters: {
            query?: {
                mode?: "dataset" | "upload";
                upload_id?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OptionsResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    history_v1_runs_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunHistory"];
                };
            };
        };
    };
    post_run_v1_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LaunchResult"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DuplicateRunsResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    run_detail_v1_runs__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_run_v1_runs__run_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CancelResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_run_v1_runs__run_id__delete_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DeleteRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SavedRun"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    rerun_v1_runs__run_id__rerun_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["RerunRequest"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RerunResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    unit_output_v1_runs__run_id__units__unit_id__output_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                unit_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_v1_uploads_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": {
                    change_goal?: string;
                    /** @description JSON encoded coded span. */
                    coded_span?: string;
                    /** Format: binary */
                    file: File;
                    /** Format: binary */
                    gold?: File;
                    language?: string;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadResponse"];
                };
            };
        };
    };
    start_audio_upload_v1_uploads_audio_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    change_goal?: string;
                    coded_span?: components["schemas"]["CodedSpan"] | null;
                    content_type?: string;
                    filename: string;
                    /** @description Gold label JSON. The service validates its contents. */
                    gold?: unknown;
                    language?: string;
                    size: number;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AudioUploadResponse"];
                };
            };
            /** @description Request Entity Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_upload_v1_uploads__upload_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                upload_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    complete_audio_upload_v1_uploads__upload_id__complete_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                upload_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    pick_speaker_v1_uploads__upload_id__speakers_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                upload_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    clinician_speaker: string;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
