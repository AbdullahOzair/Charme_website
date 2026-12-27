// frontend/src/components/common/PasswordInput.jsx
// Password input with a show/hide eye toggle. Reuses the global `.input` style,
// adds right padding for the icon so there's no layout shift, and keeps its own
// visibility state so multiple instances toggle independently.
import { useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';

const PasswordInput = ({ className = '', ...props }) => {
  const [show, setShow] = useState(false);

  return (
    <div className="relative">
      <input
        {...props}
        type={show ? 'text' : 'password'}
        className={`input pr-10 ${className}`}
      />
      <button
        type="button"
        onClick={() => setShow((v) => !v)}
        aria-label={show ? 'Hide password' : 'Show password'}
        title={show ? 'Hide password' : 'Show password'}
        aria-pressed={show}
        disabled={props.disabled}
        className="absolute inset-y-0 right-0 flex items-center px-3 text-gray-600 hover:text-gray-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-4px] rounded-xl transition-colors"
      >
        {show ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
      </button>
    </div>
  );
};

export default PasswordInput;
