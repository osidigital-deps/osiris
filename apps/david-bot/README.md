# David

David keeps the 2027 DE Growth Roadmap (the Plane project in `DAVID_PROJECT`) moving for the executive team, inside Teams.

- **Monday, 9:30 AM IST:** a status card. It shows which goals are on track, which need attention and what is due.
- **Weekdays, 9:30 AM IST:** tags the owner of anything due in a week, due tomorrow, or late.
- **Any time:** mention `@David` in the roadmap chat, or message him directly. In the chat, a reply soon after one of his messages, such as "sure", needs no tag.
- **In Excel:** ask for the tasks in Excel. A button opens a page to download the sheet and send it back; the edits come to the chat as a plan to approve. The link needs no sign-in and works for 30 days.
- **Pipeline and deals:** ask what is open, won or lost. A card groups the OneCRM deals by region, owner, stage, sales motion or month, and each group opens to its deals. Costs and margins are never shown.
- **Any other PDF, Word or Excel file:** ask for a report, brief, list or figures as a file. A button downloads it. The link needs no sign-in and works for 30 days.
- **On a timer:** ask any chat or DM he answers in for a regular check, reminder or report ("every week keep us on track"). He asks how often, when and in what format, then saves it for that chat. Ask what is scheduled to see, change or stop it, including his own Monday status and weekday reminders. Times are India time; a timed run never changes the roadmap. An EventBridge rule, `osiris-david-schedules`, looks for due ones every five minutes.

| Say                                       | What happens                                                                        |
| ----------------------------------------- | ----------------------------------------------------------------------------------- |
| `status`                                  | The status card                                                                     |
| `anything I need to worry about?`         | Up to three things, with who owns them and a suggestion                             |
| `push the ABM goal by a week`             | Saved at once, and he shows the old and new dates                                   |
| `split the ABM goal by month from April`  | A proposed plan. Nothing is saved until someone taps **Save this plan** or says yes |
| `from now on keep my status to two lines` | Remembered for that person                                                          |

Everyone in the roadmap chat can use all of this. In direct messages he answers only the people in `DAVID_EXECUTIVES`. He
reads and changes Plane with each person's own access. For someone without any, he uses the owner's, so Plane's history
shows the owner; his logs show who asked. Add people to the roadmap chat with that in mind. He
cancels tickets, and deletes them only through a plan someone has said yes to. With a PRISM key he also reads DE's
won deals and open pipeline from OneCRM, to compare with targets and goals. He can't see email, costs or margins.

## Set up

1. In Plane, add each executive to the workspace and to the roadmap project as a Member. People who aren't in the project
   can't own tickets.
2. Register a bot for David in the Teams Developer Portal. Note its ID and create a client secret.
3. Write an env file outside the repo:

   ```bash
   TEAMS_BOT_APP_ID=...
   TEAMS_BOT_APP_PASSWORD=...
   TEAMS_BOT_TENANT_ID=...
   MAX_BOT_SERVICE_TOKEN=...       # the value Max and Plane already share
   DAVID_LAMBDA_AUTH_TOKEN=...     # any long random string
   DAVID_OWNER_EMAIL=owner@example.com
   DAVID_EXECUTIVES='[{"name": "Asha", "teams_email": "owner@example.com", "plane_email": "asha@example.org"}]'
   ```

   `plane_email` is needed only when someone's Plane account uses a different address.

   To let him read OneCRM figures, add `PRISM_MCP_URL` (its MCP address) and `PRISM_API_KEY`: a PRISM key of his own with only the `read:presales` permission.
   Everyone he answers can then see DE deal amounts.

4. Deploy, then put the printed messaging endpoint into the bot registration:

   ```bash
   AWS_PROFILE=psr-osidigital-mfa bash apps/david-bot/deploy_lambda.sh --env-file /path/to/david_bot_env.txt
   ```

5. Build the Teams app and upload it in the Teams admin center:

   ```bash
   python3 deployments/teams/build_max_package.py --template david-manifest.template.json \
     --color-png deployments/teams/david-color.png --outline-png deployments/teams/david-outline.png \
     --domain <plane host> --bot-id <bot id> --out deployments/teams/david-teams-app.zip
   ```

   Keep the app ID it prints, and pass it as `--app-id` with a higher `--version` for later updates.

6. Add David to the roadmap group chat. The owner then says `@David set up this chat`. To stop: `@David leave this chat`.

To preview today's status and reminders without posting, send `POST /run` with `Authorization: Bearer
<DAVID_LAMBDA_AUTH_TOKEN>`. It posts only with the body `{"dry_run": false}`.

## Facts he keeps

Figures the roadmap doesn't hold, such as booking targets, live in his DynamoDB table and never in this public repo.
Everyone he answers can see them. Any of them adds, replaces or removes one by asking him in Teams: "save these in your
memory".

## Code

`teams_auth.py`, `context_store.py`, `mcp_agent.py` and `m365_connector.py` come from `apps/max-bot`, so a change there
also needs a David deploy. The card pieces (`card_parts.py`, `visuals.py`, `replies.py`, `preferences.py`) were copied
from Friday in the PRISM repo.

```bash
cd apps/david-bot && uv run --no-project --with pytest --with httpx --with 'PyJWT[crypto]' --with boto3 --with anthropic --with openpyxl --with defusedxml --with python-docx --with fpdf2 \
  python -m pytest -q tests
```
