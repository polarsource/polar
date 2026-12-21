import { Control, Headline, Label, Row, Window } from './Window'

/** A plan change, half way through the month. */
export const SubscriptionPreview = () => (
  <Window>
    <div className="flex w-full min-w-72 flex-col gap-6 p-6">
      <Headline name="Due today" value="$15.00" />
      <div className="flex flex-col">
        <Row name="Pro, 15 days" value="$25.00" />
        <Row name="Starter, unused" value="−$10.00" muted />
        <Row name="Renews 1 January" value="$50.00" muted />
      </div>
    </div>
  </Window>
)

/** A credit balance and the events that draw it down. */
export const CreditsPreview = () => (
  <Window>
    <div className="flex w-full min-w-72 flex-col gap-6 p-6">
      <Headline name="Balance" value="960 credits" />
      <div className="h-1.5 shrink-0 overflow-hidden rounded-full bg-[#e2e3e3]">
        <div className="h-full w-[96%] rounded-full bg-[#111112]" />
      </div>
      <div className="flex flex-col">
        <Row name="Agent run" value="−25" />
        <Row name="Agent run" value="−15" />
        <Row name="Pro, December" value="+1,000" muted />
      </div>
    </div>
  </Window>
)

const MEMBERS = ['Maya', 'Jonas', 'Priya', 'Tom']

/** The team on a plan, and who holds a seat. */
export const SeatsPreview = () => (
  <Window>
    <div className="flex w-full min-w-72 flex-col gap-6 p-6">
      <div className="flex items-center justify-between gap-6">
        <Headline name="Seats" value="6 of 10" />
        <Control tone="solid" className="h-8">
          Assign
        </Control>
      </div>
      <div className="flex flex-col">
        {MEMBERS.map((name, index) => (
          <Row
            key={name}
            name={
              <span className="flex items-center gap-3">
                <span className="flex size-6 items-center justify-center rounded-full bg-[#ebebeb]">
                  <Label>{name[0]}</Label>
                </span>
                {name}
              </span>
            }
            value={
              <span className="text-[#6b6c6e]">
                {index === 0 ? 'Just added' : 'Active'}
              </span>
            }
            className="py-2.5"
          />
        ))}
      </div>
    </div>
  </Window>
)

/** A trial on its way to the first charge. */
export const TrialPreview = () => (
  <Window>
    <div className="flex w-full min-w-72 flex-col gap-6 p-6">
      <Headline name="Trial ends in" value="9 days" />
      <div className="h-1.5 shrink-0 overflow-hidden rounded-full bg-[#e2e3e3]">
        <div className="h-full w-[36%] rounded-full bg-[#111112]" />
      </div>
      <div className="flex flex-col">
        <Row name="Pro, 14 days" value="Free" />
        <Row name="Started" value="4 December" muted />
        <Row name="First charge, 18 December" value="$50.00" muted />
      </div>
    </div>
  </Window>
)
