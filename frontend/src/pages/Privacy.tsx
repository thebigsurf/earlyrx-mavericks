import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";
import { Logo } from "../components/ui/Pulse";
import { useDocumentTitle } from "../lib/hooks";

// Set VITE_CONTACT_EMAIL at build time to the address that answers privacy requests for this deployment.
const CONTACT = (import.meta.env.VITE_CONTACT_EMAIL as string | undefined)?.trim() || "";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-8">
      <h2 className="m-0 text-lg font-semibold text-text">{title}</h2>
      <div className="mt-2 space-y-2 text-[0.9375rem] leading-relaxed text-muted">{children}</div>
    </section>
  );
}

export function Privacy() {
  useDocumentTitle("Privacy and terms");
  return (
    <div className="min-h-dvh bg-bg">
      <div className="bg-shell text-shellFg">
        <header className="mx-auto flex h-16 max-w-3xl items-center justify-between gap-3 px-4 md:px-6">
          <Logo onDark />
          <Link to="/" className="inline-flex min-h-11 items-center gap-1 rounded-md px-3 text-[0.9375rem] text-shellMuted hover:text-shellFg">
            <ArrowLeft size={16} aria-hidden="true" /> Home
          </Link>
        </header>
      </div>

      <main id="main" className="mx-auto max-w-3xl px-4 pb-16 pt-8 md:px-6">
        <h1 className="m-0 text-2xl font-semibold text-text">Privacy and terms</h1>
        <p className="mt-2 text-[0.9375rem] text-muted">
          What EarlyRx keeps, who else sees it, and what it is not for. Written for chemists, distributor staff, ASHA
          workers and health officers who use it, and for a patient who opens the Dawa Samjho page.
        </p>

        <Section title="Not medical advice">
          <p>
            EarlyRx helps a pharmacy take orders, keep its books and read a prescription back to a patient. It does not
            diagnose, prescribe or decide treatment.
            A same-salt or Jan Aushadhi suggestion, a refill reminder or an expiry warning is for the pharmacist to
            check; the pharmacist decides. Nothing is ordered, swapped or sent without the person using it saying yes.
            Dawa Samjho reads out, in fixed wording, what was entered from a prescription. It does not change the
            medicine or the dose, and it does not replace what the doctor or pharmacist told you.
          </p>
        </Section>

        <Section title="What EarlyRx keeps">
          <p>
            Orders and the words spoken for them; voice notes and photos sent in for an order; the changes a clerk makes
            and who made them (an audit log); a chemist's udhaar book and refill list, with the customer names or numbers
            the chemist chooses to enter; ASHA field reports, which ask for no names. Dawa Samjho asks for no name: the
            medicine lines entered at the counter or on the patient page go to EarlyRx's server to be read and are not
            saved there, and a photo chosen on the patient page and the doses ticked as taken stay in that browser.
          </p>
        </Section>

        <Section title="What never leaves the pharmacy">
          <p>
            Customer and patient names are not put in orders to distributors, in the outbreak signal or in the health
            officer's view. The outbreak signal counts medicine demand by pin code; it does not say who bought what.
          </p>
        </Section>

        <Section title="Who else processes speech and text">
          <p>
            Speaking into the browser uses the browser's own speech recognition; in Chrome, Google processes that audio.
            Where this deployment has a Gemini key switched on, Google Gemini reads orders and photos. Where it has a
            speech key switched on, sentences read aloud, a Dawa Samjho read-back among them, go to that speech service
            (OpenRouter, Sarvam or Google Gemini) and the audio is kept on EarlyRx's server; otherwise the device's own
            voice reads them. Dawa Samjho itself uses fixed rules and wording, not an AI model. WhatsApp intake
            and Sarvam speech-to-text are planned and are not in this build. With the key off, orders are read by
            EarlyRx's own rules on its server, and the screen says so.
          </p>
        </Section>

        <Section title="Your choices">
          <p>
            You can type instead of speaking. Under India's Digital Personal Data Protection Act, 2023, you can ask to see,
            correct or delete personal data about you, and a chemist can ask for a customer's entry to be removed from the
            udhaar book or refill list.{" "}
            {CONTACT ? (
              <>
                Write to <a className="font-semibold text-accentText" href={`mailto:${CONTACT}`}>{CONTACT}</a>.
              </>
            ) : (
              <>Write to the team that runs this site.</>
            )}
          </p>
        </Section>

        <Section title="Use of the service">
          <p>
            Use EarlyRx only for your own pharmacy, distributor or health work, or as a patient for your own
            prescription. Check every order before it goes; the app
            marks lines it is unsure of, but the order is yours. Prices for Jan Aushadhi medicines come from a supplier's
            list of April 2025 and may have changed. The service is offered as it is, without a promise that it is free of
            errors.
          </p>
        </Section>
      </main>
    </div>
  );
}
