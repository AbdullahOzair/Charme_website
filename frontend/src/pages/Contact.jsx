import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Facebook, Instagram, Mail, MapPin, MessageCircle, Plus, Send, Share2 } from 'lucide-react';
import { business, supportEmail } from '../businessContact';
import { contactAPI } from '../services/api';
import './contact.css';

const types = {
  general: 'General Inquiry',
  custom: 'Custom Bracelet Design',
  product: 'Product Information',
  order: 'Order Status',
  shipping: 'Shipping & Delivery',
  returns: 'Returns & Exchanges',
  collaboration: 'Collaboration',
  other: 'Other',
};

const mapUrl = 'https://www.google.com/maps/embed?pb=!1m18!1m12!1m3!1d830.5096856522393!2d73.10943937316478!3d33.63023743969409!2m3!1f0!2f0!3f0!3m2!1i1024!2i768!4f13.1!3m3!1m2!1s0x38dfebe4bf249235%3A0x9246e03a16c9a115!2sAnglo%20Education%20School%20System%20(Junior%20Section)!5e0!3m2!1sen!2s!4v1798450614790!5m2!1sen!2s';
const external = { target: '_blank', rel: 'noopener noreferrer' };

function DirectContact() {
  return (
    <section className="container-custom contact-direct" aria-label="Contact options">
      <div>
        <MessageCircle aria-hidden="true" />
        <h2>Let's Chat</h2>
        <p>Have a question or a custom design in mind? Message us directly.</p>
        <a href={business.whatsapp} {...external}>{business.phone}</a>
        <a className="contact-link" href={business.whatsapp} {...external}>
          Start a Chat <ArrowRight aria-hidden="true" />
        </a>
      </div>
      <div>
        <Mail aria-hidden="true" />
        <h2>Drop a Note</h2>
        <p>For order inquiries, feedback and everything in between.</p>
        <a href={'mailto:' + business.email}>{business.email}</a>
        <a className="contact-link" href={'mailto:' + business.email}>
          Email Us <ArrowRight aria-hidden="true" />
        </a>
      </div>
      <div>
        <Share2 aria-hidden="true" />
        <h2>Stay in Touch</h2>
        <p>Explore our little world of charms, creativity and beautiful details.</p>
        <div className="contact-social">
          <a href={business.instagram} aria-label="Instagram @flaircharmz" {...external}>
            <Instagram aria-hidden="true" />@flaircharmz
          </a>
          <a href={business.facebook} aria-label="Facebook" {...external}>
            <Facebook aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  );
}

function Field({ name, label, error, children }) {
  const id = 'contact-' + name;
  return (
    <div className={'contact-field contact-' + name}>
      <label htmlFor={id}>{label}</label>
      {children({
        id, name, 'aria-invalid': !!error, 'aria-describedby': error ? id + '-error' : undefined,
      })}
      {error && <p id={id + '-error'}>{error[0]}</p>}
    </div>
  );
}

function InquiryForm() {
  const [type, setType] = useState('');
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState({});
  const [feedback, setFeedback] = useState(null);
  const active = useRef(false);
  const result = useRef(null);

  async function submit(event) {
    event.preventDefault();
    if (active.current) return;
    const form = event.currentTarget;
    const payload = Object.fromEntries(new FormData(form));
    active.current = true;
    setSending(true);
    setFeedback(null);
    setErrors({});
    try {
      const { status, data } = await contactAPI.sendMessage(payload);
      if (![200, 201].includes(status) || data?.success !== true || !data.reference) {
        throw new Error('Missing confirmation');
      }
      form.reset();
      setType('');
      setFeedback({ reference: data.reference });
    } catch (error) {
      const response = error.response;
      const fields = response?.data?.errors;
      if (response?.status === 400 && fields) {
        setErrors(fields);
        setFeedback({ error: 'Please check the highlighted fields and try again.' });
      } else if (response?.status === 429) {
        setFeedback({ error: 'Too many requests. Please wait a little before trying again or contact us on WhatsApp.' });
      } else {
        setFeedback({ error: "We couldn't send your message right now. Please try again or contact us directly through WhatsApp." });
      }
    } finally {
      active.current = false;
      setSending(false);
      result.current?.focus();
    }
  }

  return (
    <form onSubmit={submit} aria-labelledby="contact-write">
      <h2 id="contact-write">Write to Us</h2>
      <fieldset disabled={sending}>
        <Field name="full_name" label="Full Name *" error={errors.full_name}>
          {props => <input {...props} autoComplete="name" required minLength={2} maxLength={120} />}
        </Field>
        <Field name="email" label="Email Address *" error={errors.email}>
          {props => <input {...props} type="email" autoComplete="email" required maxLength={254} />}
        </Field>
        <Field name="phone" label="Phone / WhatsApp Number" error={errors.phone}>
          {props => <input {...props} type="tel" autoComplete="tel" maxLength={32} />}
        </Field>
        <Field name="inquiry_type" label="Inquiry Type *" error={errors.inquiry_type}>
          {props => (
            <select {...props} value={type} required onChange={event => setType(event.target.value)}>
              <option value="" disabled>Choose a topic</option>
              {Object.entries(types).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          )}
        </Field>
        {['order', 'shipping', 'returns'].includes(type) && (
          <Field name="order_number" label="Order Number" error={errors.order_number}>
            {props => <input {...props} maxLength={100} />}
          </Field>
        )}
        <Field name="subject" label="Subject" error={errors.subject}>
          {props => <input {...props} maxLength={200} />}
        </Field>
        <Field name="message" label="Message *" error={errors.message}>
          {props => <textarea {...props} required minLength={10} maxLength={3000} rows={5}
            placeholder="Tell us a little more about how we can help..." />}
        </Field>
      </fieldset>
      <p className="contact-privacy">We'll use your details to respond to your inquiry.</p>
      <button type="submit" disabled={sending}>
        <Send size={17} aria-hidden="true" />
        {sending ? 'Sending your message...' : 'Send Your Message'}
        {!sending && <ArrowRight size={18} aria-hidden="true" />}
      </button>
      <div ref={result} tabIndex={-1} role="status" aria-live="polite" className="contact-feedback">
        {feedback?.error && <p>{feedback.error} <a href={business.whatsapp} {...external}>Start a Chat</a></p>}
        {feedback?.reference && (
          <>
            <h3>Your little note has reached us!</h3>
            <p>Thank you for getting in touch with FlairCharmz. We've received your message and look forward to helping you.</p>
            <p>Reference: {feedback.reference}</p>
          </>
        )}
      </div>
    </form>
  );
}

const questions = [
  ['Can I customize my own bracelet?', <>Yes. Describe your idea in the <Link to="/configurator">bracelet designer</Link>, then personalize the beads and charms in 3D.</>],
  ['How can I track my order?', <>Sign in and open <Link to="/orders">My Orders</Link> to see your order status. For help, select Order Status above and include your order number.</>],
  ['Where can I find shipping and delivery information?', <>Check the shipping cost at checkout. For delivery questions, <a href={supportEmail('Shipping & Returns')}>email us about shipping</a> or select Shipping &amp; Delivery above.</>],
  ['Can I request a return or exchange?', <>Select Returns &amp; Exchanges above or <a href={supportEmail('Shipping & Returns')}>email us</a> with your order number and the item you'd like to discuss.</>],
  ['How do I care for my jewelry?', <>Care depends on the materials in your piece. <a href={supportEmail('Jewelry Care')}>Ask us about jewelry care</a> and include the name of your design.</>],
];

function Help() {
  return (
    <section className="container-custom contact-help">
      <div>
        <p className="contact-label">A little help, right here</p>
        <h2>You might be<br /><em>wondering...</em></h2>
      </div>
      <div>
        {questions.map(([question, answer]) => (
          <details key={question}>
            <summary>{question}<Plus size={20} aria-hidden="true" /></summary>
            <p>{answer}</p>
          </details>
        ))}
      </div>
    </section>
  );
}

export default function Contact() {
  return (
    <div className="contact-page">
      <section className="container-custom contact-hero">
        <div>
          <p className="contact-label">We're here for you</p>
          <h1>Let's make<br /><em>a connection.</em></h1>
          <p>A question, a little inspiration, or something special in mind? We'd love to hear from you.</p>
        </div>
        <img src="/image2.jpg" alt="Delicate bracelets tied with a white ribbon" width="602" height="720"
          decoding="async" fetchPriority="high" />
      </section>
      <DirectContact />
      <section className="contact-note">
        <div className="container-custom">
          <div className="contact-intro">
            <p className="contact-label">A little note to us</p>
            <h2>Tell us what's<br /><em>on your mind.</em></h2>
            <p>From custom creations to questions about your order, we're here to make your FlairCharmz experience a little more personal.</p>
            <img src="/image13.png" alt="Pink butterfly charm bracelet beside a FlairCharmz thank-you card"
              width="1254" height="1254" loading="lazy" decoding="async" />
          </div>
          <InquiryForm />
        </div>
      </section>
      <Help />
      <section className="contact-location">
        <div className="container-custom">
          <div>
            <MapPin aria-hidden="true" />
            <h2>Our Location</h2>
            <address>{business.address}</address>
            <a className="contact-link" href="https://www.google.com/maps/search/?api=1&query=33.629922%2C73.108875" {...external}>
              Open in Google Maps <ArrowRight aria-hidden="true" />
            </a>
          </div>
          <iframe title="FlairCharmz Location" src={mapUrl} width="100%" loading="lazy"
            allowFullScreen referrerPolicy="strict-origin-when-cross-origin" />
        </div>
      </section>
    </div>
  );
}
