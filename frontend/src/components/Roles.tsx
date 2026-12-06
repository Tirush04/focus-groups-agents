const ROLES = [  // keep in step with backend/app/study.py, panel.py, highlights.py and report.py
  ['Analyst', 'Full brief and PDF', 'None yet', 'None yet', "Be faithful; don't invent features, prices or claims"],
  ['Recruiter', 'Study plan only', 'None yet; creates them', 'None yet', 'Build a realistic, varied panel with skeptics'],
  ['Panelist, first reaction', 'Product name and summary', 'Own only', 'Nothing', 'Stay in character; you are not here to be nice'],
  ['Moderator', 'Product name, summary and research questions', 'Name, group and starting view', 'Everything so far', "Ask one neutral question; probe, don't sell"],
  ['Panelist, discussion', 'Product name and summary', 'Own only', 'Everything so far', 'Answer in character; respond to others by name'],
  ['Highlighter', 'Product name and summary', 'Names only', 'Newest answers only', 'Pick out good, bad and ideas, quoting exactly'],
  ['Panelist, vote', 'Product name and summary', 'Own only', "Whole discussion, not others' votes", 'Fill in a private exit survey'],
  ['Report writer', 'Study plan only', 'Name, group and starting view', 'Whole discussion and all votes', 'Base claims on quotes; use the numbers as given'],
  ['Panelist, interview', 'Product name and summary', 'Own only', 'Whole discussion and your interview', 'Stay in character, one-on-one'],
]

/** One AI model plays every role; what differs is what each is handed. */
export default function Roles() {
  return (
    <details className="rounded-2xl border border-zinc-200 bg-white px-5">
      <summary className="flex min-h-11 cursor-pointer items-center text-sm font-medium">What each AI role receives</summary>
      <p className="pt-1 text-sm text-zinc-600">One AI model plays every role. A role knows only what it is handed here, after your review.</p>
      <div className="overflow-x-auto pb-4">
        <table className="mt-3 w-full min-w-[44rem] text-left text-sm [&_td]:py-2 [&_td]:pr-4 [&_td]:align-top [&_th]:pr-4">
          <thead className="text-zinc-500"><tr>{['Role', 'Brief', 'Persona', 'Conversation', 'Instructions'].map(h => <th key={h} scope="col" className="font-medium">{h}</th>)}</tr></thead>
          <tbody>{ROLES.map(([role, ...cells]) => (
            <tr key={role} className="border-t border-zinc-100"><th scope="row" className="py-2 align-top font-medium">{role}</th>{cells.map((c, i) => <td key={i} className="text-zinc-600">{c}</td>)}</tr>
          ))}</tbody>
        </table>
      </div>
    </details>
  )
}
