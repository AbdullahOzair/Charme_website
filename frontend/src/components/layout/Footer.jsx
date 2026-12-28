import { Link } from 'react-router-dom';
import { Mail, MessageCircle, Facebook, Instagram } from 'lucide-react';
import { business, supportEmail } from '../../businessContact';
import './footer.css';

const careTopics = ['Shipping & Returns', 'Size Guide', 'Jewelry Care', 'Frequently Asked Questions'];

export default function Footer() {
  return (
    <footer className="fc-footer">
      <div className="container-custom">
        <div className="fc-footer-grid">
          <div>
            <Link to="/" className="fc-footer-logo">
              <img src="/logo.png" alt="FlairCharmz" width="972" height="364" loading="lazy" decoding="async" />
            </Link>
            <p>Little treasures that celebrate everything that makes you, you.</p>
          </div>
          <nav aria-label="Explore">
            <h2>Explore</h2>
            <Link to="/shop">All Collections</Link>
            <Link to="/shop?ordering=-created_at">New Arrivals</Link>
            <Link to="/configurator">Design Your Own</Link>
            <Link to="/about">Our Story</Link>
          </nav>
          <nav aria-label="Customer care">
            <h2>Customer Care</h2>
            <Link to="/contact">Contact Us</Link>
            {careTopics.map(topic => (
              <a key={topic} href={supportEmail(topic)}
                aria-label={`Email us about ${topic}`}>{topic}</a>
            ))}
          </nav>
          <div>
            <h2>Let's Talk</h2>
            <a href={`mailto:${business.email}`}><Mail aria-hidden="true" />{business.email}</a>
            <a href={business.whatsapp} target="_blank" rel="noopener noreferrer">
              <MessageCircle aria-hidden="true" />{business.phone}
            </a>
            <a href={business.instagram} target="_blank" rel="noopener noreferrer">
              <Instagram aria-hidden="true" />@flaircharmz
            </a>
            <a href={business.facebook} target="_blank" rel="noopener noreferrer">
              <Facebook aria-hidden="true" />Facebook
            </a>
          </div>
        </div>
        <p className="fc-copyright">&copy; {new Date().getFullYear()} FlairCharmz. All rights reserved.</p>
      </div>
    </footer>
  );
}
